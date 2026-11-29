#!/usr/bin/env python3
"""ScreenStream - previews of the panel without the console.

Draws the panel screens with PIL and the DejaVu font (the same one as on the
console) to PNG. Useful for reviewing a translation or a layout change
without having to install it:

    python3 tools/preview.py <output_dir> [lang ...]

It produces one PNG per language with the main screens, side by side.
Requires PIL (python3-pil).
"""

import os
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(AQUI, "..", "console"), AQUI]

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

import i18n  # noqa: E402
import layout  # noqa: E402
import menu  # noqa: E402
import po2mo  # noqa: E402

FUENTES = {False: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
           True: "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}

STATUS = {"state": "on", "mode": "udp", "target": "192.168.100.215", "port": 8008,
          "fps": 30, "gop": 15, "audio": False, "language": "auto",
          "console_ip": "192.168.100.212",
          "bitrate_kbps": 1376.6, "fps_measured": 25.1, "client": "192.168.100.215"}

PANTALLAS = [
    ("home", ()),
    ("settings", ("menu",)),
    ("connection", ("menu", "accept")),
    ("quality", ("menu", "down", "down", "accept")),
    ("audio", ("menu", "down", "down", "down", "accept")),
    ("language", ("menu", "down", "down", "down", "down", "accept")),
    ("advanced", ("menu", "up", "accept", "down", "down")),
    ("port", ("menu", "up", "accept", "accept")),
    ("help", ("help",)),
    ("help-mpv", ("help", "accept")),
    ("help-vlc", ("help", "down", "accept")),
]


def _catalogos(destino):
    origen = os.path.join(AQUI, "..", "console", "locale")
    for nombre in os.listdir(origen):
        if nombre.endswith(".po"):
            with open(os.path.join(origen, nombre), encoding="utf-8") as fh:
                entradas = po2mo.parse_po(fh.read())
            carpeta = os.path.join(destino, nombre[:-3], "LC_MESSAGES")
            os.makedirs(carpeta, exist_ok=True)
            with open(os.path.join(carpeta, i18n.DOMAIN + ".mo"), "wb") as fh:
                fh.write(po2mo.compile_mo(entradas))


def dibujar(ops):
    img = Image.new("RGB", (layout.ANCHO, layout.ALTO))
    d = ImageDraw.Draw(img)
    fuentes = {}

    def fuente(size, bold):
        if (size, bold) not in fuentes:
            fuentes[(size, bold)] = ImageFont.truetype(FUENTES[bold], size)
        return fuentes[(size, bold)]

    for op in ops:
        if op["kind"] == "rect":
            caja = [op["x"], op["y"], op["x"] + op["w"] - 1, op["y"] + op["h"] - 1]
            if op["fill"]:
                d.rounded_rectangle(caja, radius=op.get("radius", 0), fill=op["color"])
            else:
                d.rounded_rectangle(caja, radius=op.get("radius", 0), outline=op["color"],
                                    width=op.get("width", 2))
        elif op["kind"] == "text":
            d.text((op["x"], op["y"]), op["text"], font=fuente(op["size"], op.get("bold")),
                   fill=op["color"])
    return img


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("usage: preview.py <output_dir> [lang ...]\n")
        return 2
    salida = argv[1]
    idiomas = argv[2:] or list(i18n.SUPPORTED)
    catalogos = os.path.join(salida, ".locale")
    _catalogos(catalogos)
    os.makedirs(salida, exist_ok=True)

    def medir(text, size, bold=False):
        return int(round(ImageFont.truetype(FUENTES[bold], size).getlength(text)))

    for lang in idiomas:
        tr = i18n.translator(lang, catalogos)
        filas = (len(PANTALLAS) + 3) // 4
        hoja = Image.new("RGB", (layout.ANCHO * 4 + 30, (layout.ALTO + 10) * filas - 10),
                         (60, 60, 60))
        for n, (nombre, acciones) in enumerate(PANTALLAS):
            nav = menu.Nav()
            for accion in acciones:
                nav.handle(accion, STATUS, [{"ip": "192.168.100.50"}])
            vista = nav.view(STATUS, [], tr, system_lang=lang,
                             notice=("Saved", {}) if nombre == "quality" else None)
            img = dibujar(layout.build(vista, medir))
            hoja.paste(img, ((n % 4) * (layout.ANCHO + 10), (n // 4) * (layout.ALTO + 10)))
        ruta = os.path.join(salida, "panel-%s.png" % lang)
        hoja.save(ruta)
        print(ruta)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
