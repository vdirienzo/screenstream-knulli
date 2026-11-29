"""Helpers for the tests: every screen of the panel, in every state and language.

They walk the menus the way the user would (with the menu.py buttons) and
compile the console/locale catalogs to a temporary directory, the same way
install.sh does.
"""

import functools
import os
import tempfile

import i18n
import menu
import po2mo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCALE_SRC = os.path.join(RAIZ, "console", "locale")

STATUS = {"state": "off", "mode": "udp", "target": "192.168.100.215", "port": 8008,
          "fps": 30, "gop": 15, "language": "auto", "console_ip": "192.168.100.212",
          "bitrate_kbps": 0, "fps_measured": 0, "client": None}

ESTADOS = [
    STATUS,
    dict(STATUS, state="on", bitrate_kbps=13760.4, fps_measured=29.9),
    dict(STATUS, state="error", error_code="no_target", target=""),
    dict(STATUS, state="error", error_code="encoder_busy"),
    dict(STATUS, state="error", error_code="daemon_down"),
    dict(STATUS, mode="http", client="192.168.100.215", state="on",
         bitrate_kbps=1200, fps_measured=24),
    dict(STATUS, mode="http", state="off"),
    dict(STATUS, mode="tcp", state="on", client=None, fps=27, gop=9),
    dict(STATUS, language="pt-BR", fps=24, gop=12),
    dict(STATUS, mode="rtp", state="on", bitrate_kbps=2600, fps_measured=30),
    dict(STATUS, mode="rtp", audio=True),
    dict(STATUS, mode="http", audio=True, state="on", client="192.168.100.215"),
    dict(STATUS, audio=True, port=65535, console_ip="192.168.100.212"),
]

CLIENTS = [{"ip": "192.168.100.%d" % n} for n in (50, 51, 52, 53, 54, 55, 56)]

# Each walk ends on a different screen.
RECORRIDOS = [
    (),                                                     # Home
    ("down",), ("down", "down"), ("down", "down", "down"), ("up",),   # each Home option
    ("menu",),                                              # Settings
    ("menu", "down"), ("menu", "down", "down"),
    ("menu", "down", "down", "down"), ("menu", "up"),
    ("menu", "accept"),                                     # Connection
    ("menu", "accept", "down"), ("menu", "accept", "up"),
    ("menu", "down", "accept"),                             # Destination
    ("menu", "down", "accept", "up"),
    ("menu", "down", "accept", "up", "accept"),             # IP editor
    ("menu", "down", "down", "accept"),                     # Quality
    ("menu", "down", "down", "accept", "down", "down"),
    ("menu", "down", "down", "down", "accept"),             # Audio
    ("menu", "down", "down", "down", "accept", "down"),
    ("down", "down", "accept"),                             # Language
    ("down", "down", "accept") + ("down",) * 7,
    ("menu", "up", "accept"),                               # Advanced
    ("menu", "up", "accept", "down"), ("menu", "up", "accept", "down", "down"),
    ("menu", "up", "accept", "up"),
    ("menu", "up", "accept", "accept"),                     # port editor
    ("menu", "up", "accept", "down", "accept"),             # FPS
    ("menu", "up", "accept", "down", "down", "accept"),     # Keyframes
    ("menu", "up", "accept", "up", "accept"),               # Restore
    ("menu", "up", "accept", "up", "accept", "down"),
    ("help",),                                              # How to watch
    ("help", "down"), ("help", "up"),
    ("help", "accept"),                                     # mpv
    ("help", "down", "accept"),                             # VLC
    ("help", "down", "down", "accept"),                     # TV or phone
    ("help", "up", "accept"),                               # if nothing arrives
]

AVISOS = [None, ("Saved", {}), ("Use a port between {min} and {max}.",
                                {"min": 1, "max": 65535}),
          (menu.TARGET_OFF, {})]


@functools.lru_cache(maxsize=None)
def catalogos():
    """Compiles console/locale/*.po (if there are any) to a temporary directory."""
    destino = tempfile.mkdtemp(prefix="screenstream-locale-")
    if os.path.isdir(LOCALE_SRC):
        for nombre in os.listdir(LOCALE_SRC):
            if nombre.endswith(".po"):
                with open(os.path.join(LOCALE_SRC, nombre), encoding="utf-8") as fh:
                    entradas = po2mo.parse_po(fh.read())
                carpeta = os.path.join(destino, nombre[:-3], "LC_MESSAGES")
                os.makedirs(carpeta)
                with open(os.path.join(carpeta, i18n.DOMAIN + ".mo"), "wb") as fh:
                    fh.write(po2mo.compile_mo(entradas))
    return destino


def traductor(lang):
    return i18n.translator(lang, catalogos())


def todas_las_vistas(tr, estados=ESTADOS, avisos=AVISOS):
    """(description, view) of every screen, in every state."""
    for status in estados:
        for acciones in RECORRIDOS:
            for aviso in avisos:
                nav = menu.Nav()
                nav.diag = aviso is None and status is estados[1]
                for accion in acciones:
                    nav.handle(accion, status, CLIENTS)
                vista = nav.view(status, CLIENTS, tr, system_lang="es-419", notice=aviso,
                                 diag_text=tr("frames {frames} · dup {dup} · drop {drop} · "
                                              "restarts {restarts} · uptime {uptime} s · "
                                              "gamepads {pads} · last: {last}").format(
                                     frames=123456, dup=12, drop=3, restarts=1,
                                     uptime=3600, pads=1, last="D-pad up"))
                yield "%s %s %s" % (status.get("mode"), status.get("state"), acciones), vista


@functools.lru_cache(maxsize=None)
def alto_real():
    """The real height of a text (ascender + descender) with the console's font.

    The layout tests used to model it as int(size * 1.15) = 20 px for 18 px,
    but pygame paints 22 px (ascender 17 + descender 5): the test saw 2 px less
    than what is on screen, and it never compared the texts against the focus
    bands, so a band that cut the descenders of the row above passed.
    """
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    rutas = {False: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             True: "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}
    if not all(os.path.exists(r) for r in rutas.values()):
        return None
    cache = {}

    def alto(size, bold=False):
        clave = (size, bool(bold))
        if clave not in cache:
            fuente = ImageFont.truetype(rutas[bold], size)
            asc, desc = fuente.getmetrics()
            cache[clave] = asc + desc
        return cache[clave]
    return alto


@functools.lru_cache(maxsize=None)
def medida_real():
    """Measures with the real DejaVu font (the one on the console), if PIL is installed."""
    try:
        from PIL import ImageFont
    except ImportError:
        return None
    rutas = {False: "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             True: "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}
    if not all(os.path.exists(r) for r in rutas.values()):
        return None
    fuentes = {}

    def medir(text, size, bold=False):
        clave = (size, bold)
        if clave not in fuentes:
            fuentes[clave] = ImageFont.truetype(rutas[bold], size)
        return int(round(fuentes[clave].getlength(str(text))))
    return medir
