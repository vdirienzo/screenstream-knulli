#!/usr/bin/env python3
"""ScreenStream - drawing of the interface.

Pure logic: it does NOT import pygame, so it can be tested on the development
PC. It receives the view that menu.py builds (already translated) and returns a
list of drawing operations that the pygame app turns into calls.

Every text is fitted to its space by measuring it: in French or Portuguese the
texts are up to 40% longer than in English. The app passes the real measure
(pygame's font); without it, a conservative estimate is used.

Lives on the console at: /userdata/screenstream/layout.py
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
FOCO = (0x26, 0x3A, 0x30)        # background of the focused row
BOTON = (0x3A, 0x42, 0x4E)       # background of the button prompts

# Estimated width per character. Measured with DejaVu: regular 0.50-0.65 em,
# bold 0.57-0.72 em. The highest is used so that it doesn't fall short.
EM_NORMAL = 0.66
EM_NEGRITA = 0.75

Y_PISTAS = 446          # button prompts bar
Y_MENSAJE = 394         # notices and errors (two lines)
LINEA_MENSAJE = 20

# The options of the main menu. There are five of them (the language is one of
# them), and they all have to fit between the URL box and the notices: with a
# step of 29 the last one ends at 390, and the notices start at 394.
Y_OPCIONES = 246
ALTO_OPCION = 32
PASO_OPCION = 29


def estimate(text, size, bold=False):
    """Estimated width of a text in px (when there's no real measure)."""
    return int(len(str(text)) * size * (EM_NEGRITA if bold else EM_NORMAL)) + 1


def texto(text, x, y, size=18, color=TEXTO, bold=False):
    return {"kind": "text", "text": str(text), "x": int(x), "y": int(y),
            "size": int(size), "color": color, "bold": bool(bold)}


def rect(x, y, w, h, color=PANEL, fill=True, width=2, radius=0):
    return {"kind": "rect", "x": int(x), "y": int(y), "w": int(w), "h": int(h),
            "color": color, "fill": bool(fill), "width": int(width),
            "radius": int(radius)}


class Lienzo:
    """Measures and fits texts with the measure it's given."""

    def __init__(self, measure=None):
        self.measure = measure or estimate
        # the texts that had to be cut: the tests require that there be none
        # in any language
        self.cortes = []

    def ancho(self, text, size, bold=False):
        return self.measure(str(text), size, bold)

    def fit(self, text, size, max_w, bold=False):
        """The text, cut with '…' if it doesn't fit in max_w."""
        text = str(text)
        if self.ancho(text, size, bold) <= max_w:
            return text
        self.cortes.append(text)
        while text and self.ancho(text + "…", size, bold) > max_w:
            text = text[:-1]
        return text.rstrip() + "…"

    def wrap(self, text, size, max_w, bold=False):
        """Splits a text into lines that fit in max_w."""
        lineas = []
        actual = ""
        # only on normal spaces: the non-breaking space (French: "Port : 8008")
        # must not split the line
        for palabra in [p for p in str(text).split(" ") if p]:
            prueba = palabra if not actual else actual + " " + palabra
            if self.ancho(prueba, size, bold) <= max_w:
                actual = prueba
                continue
            if actual:
                lineas.append(actual)
            actual = palabra if self.ancho(palabra, size, bold) <= max_w \
                else self.fit(palabra, size, max_w, bold)
        if actual:
            lineas.append(actual)
        return lineas

    def lineas(self, text, size, max_w, max_n, bold=False):
        """wrap() of up to max_n lines; whatever doesn't fit is recorded as a cut."""
        todas = self.wrap(text, size, max_w, bold)
        if len(todas) > max_n:
            self.cortes.append(text)
        return todas[:max_n]


def build(view, measure=None, cortes=None):
    """The view (from menu.Nav.view) as a list of drawing operations.

    cortes: if a list is passed, the texts that didn't fit are left there.
    """
    lz = Lienzo(measure)
    ops = [rect(0, 0, ANCHO, ALTO, color=FONDO)]
    pantalla = view.get("screen")
    if pantalla == "home":
        ops += _inicio(view, lz)
    elif pantalla == "editor":
        ops += _editor(view, lz)
    elif pantalla == "help":
        ops += _ayuda(view, lz)
    else:
        ops += _lista(view, lz)
    ops += _mensaje(view.get("message"), lz)
    ops += _pistas(view.get("hints") or [], lz)
    if cortes is not None:
        cortes.extend(lz.cortes)
    return ops


def _titulo(text, lz, derecha=""):
    ops = []
    hueco = ANCHO - 2 * MARGEN
    if derecha:
        derecha = lz.fit(derecha, 15, hueco // 2)
        w = lz.ancho(derecha, 15)
        ops.append(texto(derecha, ANCHO - MARGEN - w, 22, 15, TENUE))
        hueco -= w + 16
    ops.append(texto(lz.fit(text, 24, hueco, True), MARGEN, 16, 24, TEXTO, True))
    return ops


def _color_estado(state):
    return {"on": VERDE, "error": ROJO}.get(state, GRIS)


def _inicio(view, lz):
    ops = _titulo(view.get("title", ""), lz, view.get("corner", ""))
    color = _color_estado(view.get("state"))
    dentro = ANCHO - 2 * MARGEN - 40

    # the status card
    ops.append(rect(MARGEN, 56, ANCHO - 2 * MARGEN, 132, color=PANEL, radius=8))
    ops.append(rect(MARGEN, 56, ANCHO - 2 * MARGEN, 132, color=color, fill=False,
                    width=3, radius=8))
    ops.append(texto(lz.fit(view.get("state_text", ""), 36, dentro, True),
                     MARGEN + 20, 66, 36, color, True))
    lineas = view.get("lines") or []
    for i, linea in enumerate(lineas[:2]):
        ops.append(texto(lz.fit(linea, 17 if i == 0 else 16, dentro),
                         MARGEN + 20, 112 + i * 23, 17 if i == 0 else 16,
                         TEXTO if i == 0 else TENUE))
    if view.get("diag"):
        # technical: two small lines at the bottom of the card
        for i, linea in enumerate(lz.lineas(view["diag"], 13, dentro, 2)):
            ops.append(texto(linea, MARGEN + 20, 156 + i * 15, 13, TENUE))

    # the URL to open in VLC, highlighted: the label on top so that the URL
    # has the whole width (an HTTP URL is long)
    ops.append(rect(MARGEN, 192, ANCHO - 2 * MARGEN, 48, color=PANEL, radius=8))
    hueco = ANCHO - 2 * MARGEN - 32
    ops.append(texto(lz.fit(view.get("url_label", ""), 13, hueco), MARGEN + 16, 197, 13, TENUE))
    # a long URL (the RTP SDP) is drawn smaller before being cut: if it gets cut it
    # can no longer be copied
    url = view.get("url", "")
    size = next((n for n in (20, 18, 16, 14) if lz.ancho(url, n, True) <= hueco), 14)
    ops.append(texto(lz.fit(url, size, hueco, True), MARGEN + 16, 214 + (20 - size) // 2,
                     size, AZUL, True))

    # the options
    y = Y_OPCIONES
    for item in view.get("items") or []:
        ops += _fila(item["label"], item.get("value", ""), item.get("focused"),
                     True, False, False, y, ALTO_OPCION, lz)
        y += PASO_OPCION
    return ops


def _fila(label, value, focused, enabled, current, more, y, alto, lz, marca=False):
    ops = []
    x0, x1 = MARGEN, ANCHO - MARGEN
    if focused:
        ops.append(rect(x0, y, x1 - x0, alto - 4, color=FOCO, radius=6))
        ops.append(rect(x0, y, 4, alto - 4, color=VERDE))
    color = VERDE if focused else (TEXTO if enabled else GRIS)
    x = x0 + 16
    if marca:
        if current:
            ops.append(texto("●", x, y + 6, 16, VERDE if focused else AZUL))
        x += 24
    derecha = x1 - 16
    if more:
        ops.append(texto("›", derecha - 8, y + 3, 22, TENUE if enabled else GRIS))
        derecha -= 22
    hueco = derecha - x
    if value:
        w_label = lz.ancho(label, 18)
        w_value = lz.ancho(value, 17)
        if w_label + 16 + w_value > hueco:
            # the label has priority, but the value keeps at least 45%
            max_value = max(hueco - w_label - 16, int(hueco * 0.45))
            w_value = min(w_value, max_value)
        value = lz.fit(value, 17, w_value)
        w_value = lz.ancho(value, 17)
        ops.append(texto(value, derecha - w_value, y + 7, 17,
                         (TEXTO if focused else TENUE) if enabled else GRIS))
        hueco -= w_value + 16
    ops.append(texto(lz.fit(label, 18, hueco), x, y + 6, 18, color))
    return ops


FILAS_VISIBLES = 6


def _lista(view, lz):
    ops = _titulo(view.get("title", ""), lz)
    filas = view.get("rows") or []
    marca = any(f.get("current") for f in filas) or not any(f.get("more") for f in filas)
    focus = next((i for i, f in enumerate(filas) if f.get("focused")), 0)
    # if they don't fit, the window follows the focus
    inicio = max(0, min(focus - FILAS_VISIBLES // 2, len(filas) - FILAS_VISIBLES))
    visibles = filas[inicio:inicio + FILAS_VISIBLES]
    y = 58
    for f in visibles:
        ops += _fila(f["label"], f.get("value", ""), f.get("focused"), f.get("enabled", True),
                     f.get("current"), f.get("more"), y, 40, lz, marca=marca)
        y += 40
    if inicio > 0:
        ops.append(texto("▲", ANCHO - MARGEN - 14, 40, 13, TENUE))
    if inicio + FILAS_VISIBLES < len(filas):
        ops.append(texto("▼", ANCHO - MARGEN - 14, 58 + FILAS_VISIBLES * 40 - 6, 13, TENUE))

    desc = view.get("description")
    if desc:
        ops.append(rect(MARGEN, 304, ANCHO - 2 * MARGEN, 1, color=PANEL))
        for i, linea in enumerate(lz.lineas(desc, 16, ANCHO - 2 * MARGEN, 3)):
            ops.append(texto(linea, MARGEN, 314 + i * 21, 16, TENUE))
    return ops


def _editor(view, lz):
    ops = _titulo(view.get("title", ""), lz)
    ops.append(texto(lz.fit(view.get("subtitle", ""), 17, ANCHO - 2 * MARGEN),
                     MARGEN, 56, 17, TENUE))
    grupos = view.get("groups") or []
    sep = view.get("separator", "")
    elegido = view.get("index", 0)
    size = 48
    hueco_sep = lz.ancho(sep, size, True) + 12 if sep else 14
    anchos = [lz.ancho(g, size, True) for g in grupos]
    total = sum(anchos) + hueco_sep * max(0, len(grupos) - 1)
    x = max(MARGEN, (ANCHO - total) // 2)
    # in the port, leading zeros are dimmed: "08008" reads as 8008
    ceros = 0
    if not sep:
        while ceros < len(grupos) - 1 and grupos[ceros] == "0":
            ceros += 1
    for i, g in enumerate(grupos):
        if i == elegido:
            ops.append(rect(x - 8, 104, anchos[i] + 16, 68, color=FOCO, radius=8))
            ops.append(rect(x - 8, 104, anchos[i] + 16, 68, color=VERDE, fill=False,
                            width=3, radius=8))
            color = VERDE
        else:
            color = GRIS if i < ceros else TEXTO
        ops.append(texto(g, x, 112, size, color, True))
        x += anchos[i]
        if sep and i < len(grupos) - 1:
            ops.append(texto(sep, x + 2, 112, size, TENUE, True))
        x += hueco_sep
    nota = view.get("note")
    if nota:
        ops.append(texto(lz.fit(nota, 17, ANCHO - 2 * MARGEN), MARGEN, 204, 17, TEXTO))
    return ops


def _ayuda(view, lz):
    ops = _titulo(view.get("title", ""), lz)
    y = 60
    for paso in view.get("steps") or []:
        codigo = paso.get("style") == "code"
        size = 16 if codigo else 17
        for linea in lz.wrap(paso["text"], size, ANCHO - 2 * MARGEN - (16 if codigo else 0)):
            if y > Y_MENSAJE - 22:
                lz.cortes.append(linea)
                break
            ops.append(texto(linea, MARGEN + (16 if codigo else 0), y, size,
                             AZUL if codigo else TEXTO))
            y += 22
        y += 8
    return ops


def _mensaje(mensaje, lz):
    if not mensaje or not mensaje.get("text"):
        return []
    color = ROJO if mensaje.get("kind") == "error" else VERDE
    ops = []
    for i, linea in enumerate(lz.lineas(mensaje["text"], 16, ANCHO - 2 * MARGEN, 2, True)):
        ops.append(texto(linea, MARGEN, Y_MENSAJE + i * LINEA_MENSAJE, 16, color, True))
    return ops


def _pistas(pistas, lz):
    """The button prompts bar: [A] Select  [B] Back ..."""
    ops = [rect(0, Y_PISTAS - 8, ANCHO, 1, color=PANEL)]
    x = MARGEN
    for tecla, accion in pistas:
        w_tecla = lz.ancho(tecla, 13, True)
        w_insignia = max(22, w_tecla + 12)
        w_accion = lz.ancho(accion, 15)
        if x + w_insignia + 6 + w_accion > ANCHO - MARGEN:
            # it doesn't fit: left out (never one on top of another)
            lz.cortes.append(accion)
            break
        ops.append(rect(x, Y_PISTAS, w_insignia, 22, color=BOTON, radius=11))
        ops.append(texto(tecla, x + (w_insignia - w_tecla) // 2, Y_PISTAS + 3, 13, TEXTO, True))
        x += w_insignia + 6
        ops.append(texto(accion, x, Y_PISTAS + 2, 15, TENUE))
        x += w_accion + 18
    return ops
