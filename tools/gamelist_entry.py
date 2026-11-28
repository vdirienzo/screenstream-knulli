#!/usr/bin/env python3
"""ScreenStream - entrada del menu Ports de EmulationStation.

Escribe (o replaces) la entrada <game id="900001"> en un gamelist.xml con la
descripcion de como usar la aplicacion. Se ejecuta en la consola desde
install.sh, pero es logica pura y se puede testear en el PC.

    python3 gamelist-entry.py /userdata/roms/ports/gamelist.xml
"""

import os
import re
import sys
import xml.etree.ElementTree as ET

GAME_ID = "900001"
PATH = "./ScreenStream.sh"
NAME = "ScreenStream"
IMAGE = "./images/ScreenStream-image.png"
THUMB = "./images/ScreenStream-thumb.png"

DESC = """Envia la pantalla de la consola a tu TV o monitor por WiFi, en tiempo real (latencia ~0,9 s). Solo imagen: el audio sigue sonando en la consola. Un solo reproductor a la vez.

COMO SE USA
1. START > Ports > ScreenStream. Se abre el panel de control.
2. Con A enciendes o apagas el stream; con B sales a ES (el stream sigue emitiendo).
3. El panel te dice a que IP y puerto tiene que apuntar el reproductor de la TV.

EN LA TV
   vlc --network-caching=100 udp://@:8008
   (en un PC tambien vale: http://192.168.100.212:8008/stream.ts)

Si el UDP no llega, la TV debe estar en la MISMA red que la consola (CLAROWIFI1); el router aisla la red de invitados. Desde un PC de esa red se anuncia el cliente con:
   echo x | nc -u -w1 192.168.100.212 8007

En el panel tambien se cambian modo, destino, puerto, FPS y GOP con la cruceta."""

GAME = """\t<game id="{id}">
\t\t<path>{path}</path>
\t\t<name>{name}</name>
\t\t<desc>{desc}</desc>
\t\t<image>{image}</image>
\t\t<thumbnail>{thumb}</thumbnail>
\t\t<marquee>{image}</marquee>
\t\t<releasedate>20261128T000000</releasedate>
\t\t<developer>KNULLI community</developer>
\t\t<publisher>Local</publisher>
\t\t<genre>Utilidad / Streaming</genre>
\t\t<players>1</players>
\t\t<lang>es</lang>
\t</game>
"""


def _escape(text):
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def update(path):
    """Escribe la entrada de ScreenStream en el gamelist. Devuelve el numero
    de entradas de ScreenStream que quedan."""
    try:
        with open(path, encoding="utf-8") as fh:
            xml = fh.read()
    except OSError:
        xml = '<?xml version="1.0"?>\n<gameList>\n</gameList>\n'

    # quitar la entrada anterior (la mia y cualquier otra con ese path)
    xml = re.sub(r"[ \t]*<game id=\"900001\">.*?</game>\n", "", xml, flags=re.S)
    xml = re.sub(r"[ \t]*<game[^>]*>(?:(?!</game>).)*?ScreenStream\.sh(?:(?!</game>).)*?</game>\n",
                 "", xml, flags=re.S)

    game = GAME.format(id=GAME_ID, path=PATH, name=NAME, desc=_escape(DESC),
                       image=IMAGE, thumb=THUMB)
    if "</gameList>" in xml:
        xml = xml.replace("</gameList>", game + "</gameList>")
    else:
        xml = xml.rstrip() + "\n" + game + "</gameList>\n"

    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(xml)
    os.replace(tmp, path)

    with open(path, encoding="utf-8") as fh:
        tree = ET.parse(fh)
    return len([g for g in tree.getroot().findall("game")
                if PATH in (g.findtext("path") or "")])


def main():
    if len(sys.argv) < 2:
        print("uso: gamelist-entry.py <gamelist.xml>", file=sys.stderr)
        return 2
    print("entradas ScreenStream: %d" % update(sys.argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
