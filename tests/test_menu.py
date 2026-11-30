"""Tests of the panel menus.

menu.py is a pure state machine: (screen, button) -> (new screen, effects).
The effects (toggle the stream, save a setting, exit) are executed by ui.py.
Nothing changes until A confirms, and B always backs out without touching
anything: that's what makes the panel safe for a basic user (on 2026-11-28
the port moved from 8008 to 8006 just by touching the D-pad).
"""

import re

import i18n
import menu
import sscfg

STATUS = {"state": "off", "mode": "udp", "target": "192.168.100.215", "port": 8008,
          "fps": 30, "gop": 15, "language": "auto", "console_ip": "192.168.100.212",
          "bitrate_kbps": 0, "fps_measured": 0, "client": None}

EN = i18n.translator("en")


def _nav(*acciones, status=None, clients=()):
    nav = menu.Nav()
    efectos = []
    for accion in acciones:
        efectos = nav.handle(accion, status or STATUS, clients)
    return nav, efectos


def _vista(nav, status=None, tr=EN, clients=(), **kw):
    return nav.view(status or STATUS, clients, tr, system_lang="en", **kw)


def _focused(vista):
    filas = vista.get("rows") or vista.get("items")
    return [f for f in filas if f.get("focused")][0]


def _ir_a(nav, etiqueta, status=None):
    """Moves the focus down to the row with that label (the way the user would)."""
    for _ in range(20):
        if _focused(_vista(nav, status))["label"] == etiqueta:
            return
        nav.handle("down", status or STATUS, ())
    raise AssertionError("there's no row %r" % etiqueta)


# --- Home --------------------------------------------------------------------


def test_al_abrir_a_enciende_el_stream_como_siempre():
    nav, efectos = _nav("accept")
    assert efectos == [("toggle",)]


def test_la_primera_opcion_dice_lo_que_va_a_hacer():
    off = _focused(_vista(menu.Nav(), dict(STATUS, state="off")))["label"]
    on = _focused(_vista(menu.Nav(), dict(STATUS, state="on")))["label"]
    assert off == "Start streaming"
    assert on == "Stop streaming"


def test_b_en_el_inicio_sale():
    _, efectos = _nav("back")
    assert efectos == [("quit",)]


def test_salir_desde_la_lista():
    nav = menu.Nav()
    _ir_a(nav, "Exit")
    assert nav.handle("accept", STATUS, ()) == [("quit",)]


def test_la_lista_del_inicio_da_la_vuelta():
    nav, _ = _nav("up")
    assert _focused(_vista(nav))["label"] == "Exit"


def test_el_inicio_tiene_el_idioma():
    # the language is in the main menu, right after the Settings
    items = [f["label"] for f in _vista(menu.Nav())["items"]]
    assert items == ["Start streaming", "Settings", "Language", "How to watch", "Exit"]


def test_start_abre_los_ajustes_y_b_vuelve():
    nav, _ = _nav("menu")
    assert _vista(nav)["title"] == "Settings"
    nav.handle("back", STATUS, ())
    assert _vista(nav)["screen"] == "home"


def test_start_desde_un_submenu_vuelve_al_inicio():
    nav, _ = _nav("menu")
    _ir_a(nav, "Advanced")
    nav.handle("accept", STATUS, ())
    assert _vista(nav)["title"] == "Advanced"
    nav.handle("menu", STATUS, ())
    assert _vista(nav)["screen"] == "home"


def test_select_abre_la_ayuda():
    nav, _ = _nav("help")
    assert _vista(nav)["title"] == "How to watch"
    nav.handle("back", STATUS, ())
    assert _vista(nav)["screen"] == "home"


def test_y_alterna_el_diagnostico():
    nav, efectos = _nav("diag")
    assert efectos == []
    assert nav.diag
    nav.handle("diag", STATUS, ())
    assert not nav.diag


# --- Settings ----------------------------------------------------------------


def _ajustes():
    nav, _ = _nav("menu")
    return nav


def test_los_ajustes_muestran_el_valor_de_cada_opcion():
    filas = {f["label"]: f["value"] for f in _vista(_ajustes())["rows"]}
    assert filas["Connection"] == "Send to a device (UDP)"
    assert filas["Destination"] == "192.168.100.215"
    assert filas["Quality"] == "Smooth"
    assert "Advanced" in filas


def test_el_idioma_no_esta_en_los_ajustes():
    # it's in the main menu: changing it is one click, not a trip through Settings
    etiquetas = [f["label"] for f in _vista(_ajustes())["rows"]]
    assert "Language" not in etiquetas


def test_la_opcion_enfocada_se_explica():
    vista = _vista(_ajustes())
    assert vista["description"]


def test_moverse_por_los_ajustes_no_cambia_nada():
    nav = _ajustes()
    for accion in ("down", "down", "up", "left", "right", "page_next", "page_prev"):
        assert nav.handle(accion, STATUS, ()) == []


def test_elegir_la_conexion_http():
    nav = _ajustes()
    nav.handle("accept", STATUS, ())          # Connection
    vista = _vista(nav)
    assert vista["title"] == "Connection"
    # the current one is marked and has the focus when the list opens
    assert _focused(vista)["label"] == "Send to a device (UDP)"
    assert _focused(vista)["current"]
    nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"mode": "http"})]
    assert _vista(nav)["title"] == "Settings"


def test_b_en_una_lista_cancela_sin_tocar_nada():
    nav = _ajustes()
    nav.handle("accept", STATUS, ())
    nav.handle("down", STATUS, ())
    assert nav.handle("back", STATUS, ()) == []
    assert _vista(nav)["title"] == "Settings"


def test_el_destino_no_se_usa_fuera_de_udp():
    http = dict(STATUS, mode="http")
    nav, _ = _nav("menu", status=http)
    _ir_a(nav, "Destination", http)
    fila = _focused(_vista(nav, http))
    assert not fila["enabled"]
    efectos = nav.handle("accept", http, ())
    assert efectos and efectos[0][0] == "notice"
    # the notice says what to do, it doesn't repeat the description that's already on screen
    vista = nav.view(http, (), EN, system_lang="en",
                     notice=(efectos[0][1], efectos[0][2]))
    assert vista["message"]["text"] != vista["description"]
    assert _vista(nav, http)["title"] == "Settings"


def test_el_destino_lista_los_equipos_anunciados():
    clients = [{"ip": "192.168.100.50"}, {"ip": "192.168.100.215"}]
    nav = _ajustes()
    _ir_a(nav, "Destination")
    nav.handle("accept", STATUS, clients)
    etiquetas = [f["label"] for f in _vista(nav, clients=clients)["rows"]]
    assert etiquetas[0] == "192.168.100.215"          # the current one, first
    assert "192.168.100.50" in etiquetas
    assert etiquetas.count("192.168.100.215") == 1     # without duplicates
    assert etiquetas[-1] == "Enter IP manually…"
    nav.handle("down", STATUS, clients)
    assert nav.handle("accept", STATUS, clients) == [("set", {"target": "192.168.100.50"})]


def test_escribir_la_ip_a_mano():
    nav = _ajustes()
    _ir_a(nav, "Destination")
    nav.handle("accept", STATUS, ())
    nav.handle("up", STATUS, ())                       # the last one: manual entry
    nav.handle("accept", STATUS, ())
    vista = _vista(nav)
    assert vista["screen"] == "editor"
    assert vista["groups"] == ["192", "168", "100", "215"]
    assert vista["index"] == 3
    nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"target": "192.168.100.214"})]
    assert _vista(nav)["title"] == "Settings"


def test_sin_destino_el_editor_empieza_con_la_red_de_la_consola():
    sin = dict(STATUS, target="")
    nav, _ = _nav("menu", status=sin)
    _ir_a(nav, "Destination", sin)
    nav.handle("accept", sin, ())
    nav.handle("up", sin, ())
    nav.handle("accept", sin, ())
    assert _vista(nav, sin)["groups"] == ["192", "168", "100", "212"]


def test_el_editor_de_ip_l1_r1_van_de_diez_en_diez():
    nav = _ajustes()
    _ir_a(nav, "Destination")
    nav.handle("accept", STATUS, ())
    nav.handle("up", STATUS, ())
    nav.handle("accept", STATUS, ())
    nav.handle("page_prev", STATUS, ())
    assert _vista(nav)["groups"][3] == "205"


def test_el_editor_b_cancela():
    nav = _ajustes()
    _ir_a(nav, "Destination")
    nav.handle("accept", STATUS, ())
    nav.handle("up", STATUS, ())
    nav.handle("accept", STATUS, ())
    nav.handle("down", STATUS, ())
    assert nav.handle("back", STATUS, ()) == []
    assert _vista(nav)["title"] == "Settings"


def test_la_calidad_cambia_fps_y_gop_de_una_vez():
    nav = _ajustes()
    _ir_a(nav, "Quality")
    nav.handle("accept", STATUS, ())
    assert _focused(_vista(nav))["label"] == "Smooth"
    nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"fps": 24, "gop": 12})]


def test_los_presets_salen_del_banco_de_latencia():
    valores = {clave: v for clave, _, _, v in menu.QUALITY}
    assert valores["smooth"] == {"fps": sscfg.DEFAULT_CONFIG["fps"],
                                 "gop": sscfg.DEFAULT_CONFIG["gop"]}
    # the same full-picture refresh in all of them: half a second
    assert valores["balanced"] == {"fps": 24, "gop": 12}
    assert valores["light"] == {"fps": 20, "gop": 10}


def test_una_calidad_a_mano_sale_como_personalizada():
    raro = dict(STATUS, fps=27, gop=9)
    filas = {f["label"]: f["value"] for f in _vista(_nav("menu", status=raro)[0], raro)["rows"]}
    assert filas["Quality"] == "Custom (27 fps)"


def test_elegir_el_idioma():
    nav = menu.Nav()
    _ir_a(nav, "Language")
    nav.handle("accept", STATUS, ())
    etiquetas = [f["label"] for f in _vista(nav)["rows"]]
    assert etiquetas == ["Automatic (English)", "English", "Español (Latinoamérica)",
                         "Português (Brasil)", "Français", "Italiano", "Deutsch", "Русский"]
    for _ in range(4):
        nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"language": "fr"})]


def test_el_idioma_se_abre_desde_el_inicio():
    # one click: A on the Language row of the main menu opens the list of
    # languages right away (no Settings in between)
    nav = menu.Nav()
    _ir_a(nav, "Language")
    nav.handle("accept", STATUS, ())
    vista = _vista(nav)
    assert vista["screen"] == "list"
    assert vista["title"] == "Language"
    assert _focused(vista)["label"] == "Automatic (English)"


def test_b_en_la_lista_de_idiomas_vuelve_al_inicio():
    nav = menu.Nav()
    _ir_a(nav, "Language")
    nav.handle("accept", STATUS, ())
    nav.handle("back", STATUS, ())
    assert _vista(nav)["screen"] == "home"


def test_el_idioma_elegido_se_ve_con_su_nombre():
    fr = dict(STATUS, language="fr")
    items = {f["label"]: f.get("value", "") for f in _vista(menu.Nav(), fr)["items"]}
    assert items["Language"] == "Français"


# --- Advanced ----------------------------------------------------------------


def _avanzado(status=None):
    nav, _ = _nav("menu", status=status)
    _ir_a(nav, "Advanced", status)
    nav.handle("accept", status or STATUS, ())
    return nav


def test_el_puerto_se_edita_cifra_a_cifra():
    nav = _avanzado()
    nav.handle("accept", STATUS, ())                   # Port
    vista = _vista(nav)
    assert vista["groups"] == list("08008")
    assert vista["index"] == 4                          # the units: 8008 -> 8006
    nav.handle("down", STATUS, ())
    nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"port": 8006})]


def test_la_cifra_del_puerto_da_la_vuelta():
    nav = _avanzado()
    nav.handle("accept", STATUS, ())
    nav.handle("left", STATUS, ())
    nav.handle("left", STATUS, ())                      # the hundreds: 0
    nav.handle("down", STATUS, ())
    assert _vista(nav)["groups"] == list("08908")


def test_un_puerto_imposible_no_se_guarda():
    uno = dict(STATUS, port=1)
    nav = _avanzado(uno)
    nav.handle("accept", uno, ())
    nav.handle("down", uno, ())                         # 00001 -> 00000
    efectos = nav.handle("accept", uno, ())
    assert efectos and efectos[0][0] == "notice"
    assert efectos[0][3] == "error", "a validation error isn't shown in green"
    assert _vista(nav, uno)["screen"] == "editor"


def test_los_fps_incluyen_el_valor_actual_aunque_sea_raro():
    raro = dict(STATUS, fps=27)
    nav = _avanzado(raro)
    _ir_a(nav, "Frames per second", raro)
    nav.handle("accept", raro, ())
    vista = _vista(nav, raro)
    assert "27" in [f["label"] for f in vista["rows"]]
    assert _focused(vista)["label"] == "27"


def test_los_keyframes_se_explican_en_segundos():
    nav = _avanzado()
    _ir_a(nav, "Keyframes")
    filas = {f["label"]: f["value"] for f in _vista(nav)["rows"]}
    assert filas["Keyframes"] == "Every 15 frames (0.5 s)"


def test_los_segundos_usan_la_coma_del_idioma():
    nav = _avanzado()
    pt = i18n.translator("pt-BR", "/no/existe")          # without a catalog: number only
    filas = {f["label"]: f["value"] for f in _vista(nav, tr=pt)["rows"]}
    assert filas["Keyframes"] == "Every 15 frames (0,5 s)"


def test_restablecer_vuelve_a_los_valores_recomendados():
    nav = _avanzado(dict(STATUS, port=8006, fps=20, gop=10))
    _ir_a(nav, "Restore recommended settings")
    nav.handle("accept", STATUS, ())
    nav.handle("up", STATUS, ())                        # from Cancel to Restore
    efectos = nav.handle("accept", STATUS, ())
    assert efectos == [("set", {"port": sscfg.DEFAULT_CONFIG["port"],
                                "fps": sscfg.DEFAULT_CONFIG["fps"],
                                "gop": sscfg.DEFAULT_CONFIG["gop"]})]


def test_restablecer_se_puede_cancelar():
    nav = _avanzado()
    _ir_a(nav, "Restore recommended settings")
    nav.handle("accept", STATUS, ())
    # the confirmation opens on Cancel: an A, A by mistake doesn't restore anything
    assert _focused(_vista(nav))["label"] == "Cancel"
    assert nav.handle("accept", STATUS, ()) == []
    assert _vista(nav)["title"] == "Advanced"


# --- what the Home screen says --------------------------------------------------


def _textos(vista):
    textos = []

    def recorrer(x):
        if isinstance(x, str):
            textos.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("screen", "state", "kind", "style"):
                    recorrer(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                recorrer(v)
    recorrer(vista)
    return textos


def test_el_inicio_dice_la_url_de_vlc_y_el_destino():
    textos = _textos(_vista(menu.Nav(), dict(STATUS, state="on", bitrate_kbps=1376.6,
                                              fps_measured=25.14)))
    assert "udp://@:8008" in textos
    assert any("192.168.100.215" in t for t in textos)
    assert any("1377 kbps" in t and "25 fps" in t for t in textos)


def test_la_url_http_usa_la_ip_de_la_consola():
    assert menu.vlc_url({"mode": "http", "port": 8008, "console_ip": "10.0.0.2"}) == \
        "http://10.0.0.2:8008/stream.ts"
    assert menu.vlc_url({"mode": "tcp", "port": 9000, "console_ip": "10.0.0.2"}) == \
        "tcp://10.0.0.2:9000"
    assert menu.vlc_url({"mode": "udp", "port": 8008}) == "udp://@:8008"


def test_los_errores_del_daemon_se_traducen_por_codigo():
    vista = _vista(menu.Nav(), dict(STATUS, state="error", error_code="port_busy",
                                    last_error="el puerto 8008 ya esta ocupado"))
    assert vista["message"]["text"] == "Port 8008 is already in use."
    assert vista["message"]["kind"] == "error"


def test_un_error_sin_codigo_conocido_se_muestra_tal_cual():
    vista = _vista(menu.Nav(), dict(STATUS, state="error", error_code=None,
                                    last_error="algo raro"))
    assert "algo raro" in vista["message"]["text"]


def test_el_aviso_de_la_app_se_traduce_al_dibujar():
    vista = _vista(menu.Nav(), notice=("Port {port} is already in use.", {"port": 9}))
    assert vista["message"]["text"] == "Port 9 is already in use."


def test_la_ayuda_explica_el_cortafuegos_en_udp():
    nav, _ = _guia("If nothing arrives")
    textos = " ".join(_textos(_vista(nav)))
    assert "firewall" in textos and "UDP port 8008" in textos
    assert "echo x | nc -u -w1 192.168.100.212 8007" in textos


# --- how to watch: one guide per app ----------------------------------------------
# What a user needs is the steps for the app they have, not a list of URLs: mpv
# is the one with the least delay, VLC the best known, and on a TV or phone it's VLC
# or Kodi. The steps follow the console's mode (and its sound).

AYUDAS = ["mpv on a PC", "VLC on a PC", "A TV or phone", "If nothing arrives"]


def _guia(nombre, status=None):
    nav, _ = _nav("help", status=status)
    _ir_a(nav, nombre, status)
    return nav, nav.handle("accept", status or STATUS, ())


def test_la_ayuda_es_una_lista_de_aplicaciones():
    vista = _vista(_nav("help")[0])
    assert vista["screen"] == "list" and vista["title"] == "How to watch"
    assert [f["label"] for f in vista["rows"]] == AYUDAS
    assert vista["description"]          # what each one is, in a line


def test_mpv_en_udp_con_su_linea_de_baja_latencia():
    nav, _ = _guia("mpv on a PC")
    vista = _vista(nav)
    assert vista["screen"] == "help" and vista["title"] == "mpv on a PC"
    codigo = [p["text"] for p in vista["steps"] if p["style"] == "code"]
    assert "mpv --profile=low-latency --untimed udp://@:8008" in codigo
    assert "tools/watch.sh --mode udp" in codigo


def test_mpv_con_sonido_no_sincroniza_la_imagen_con_el_audio():
    # mpv holds the picture until the audio catches up: that is where the
    # delay with sound comes from (measured: 1,36 s with the default and
    # 0,21 s with --video-sync=desync)
    status = dict(STATUS, audio=True)
    nav, _ = _guia("mpv on a PC", status)
    codigo = [p["text"] for p in _vista(nav, status)["steps"] if p["style"] == "code"]
    assert "mpv --profile=low-latency --video-sync=desync udp://@:8008" in codigo
    assert "tools/watch.sh --mode udp --audio" in codigo


def test_mpv_en_http_abre_el_enlace_de_la_consola():
    status = dict(STATUS, mode="http")
    nav, _ = _guia("mpv on a PC", status)
    codigo = [p["text"] for p in _vista(nav, status)["steps"] if p["style"] == "code"]
    assert "mpv --profile=low-latency --untimed http://192.168.100.212:8008/stream.ts" in codigo
    assert "tools/watch.sh --mode http --host 192.168.100.212" in codigo


def test_vlc_con_la_cache_de_cada_modo():
    nav, _ = _guia("VLC on a PC")
    textos = " ".join(_textos(_vista(nav)))
    assert "udp://@:8008" in textos and "60 ms" in textos
    assert "Clock jitter" in textos
    http = dict(STATUS, mode="http")
    nav, _ = _guia("VLC on a PC", http)
    assert "100 ms" in " ".join(_textos(_vista(nav, http)))


def test_en_la_tele_el_enlace_y_la_cache():
    http = dict(STATUS, mode="http")
    nav, _ = _guia("A TV or phone", http)
    textos = " ".join(_textos(_vista(nav, http)))
    assert "http://192.168.100.212:8008/stream.ts" in textos and "100 ms" in textos
    assert "Kodi" in textos


def test_si_no_llega_nada_en_rtp_nombra_los_puertos():
    # RTP: the video's RTCP on the next port, and with sound its own pair of ports
    rtp = dict(STATUS, mode="rtp")
    nav, _ = _guia("If nothing arrives", rtp)
    assert "UDP ports 8008-8009" in " ".join(_textos(_vista(nav, rtp)))
    rtp_audio = dict(rtp, audio=True)
    nav, _ = _guia("If nothing arrives", rtp_audio)
    assert "UDP ports 8008-8011" in " ".join(_textos(_vista(nav, rtp_audio)))


def test_en_http_si_no_llega_nada_un_solo_dispositivo():
    http = dict(STATUS, mode="http")
    nav, _ = _guia("If nothing arrives", http)
    textos = " ".join(_textos(_vista(nav, http)))
    assert "Only one device" in textos and "firewall" not in textos


def test_los_pasos_van_numerados():
    nav, _ = _guia("VLC on a PC")
    texto = [p["text"] for p in _vista(nav)["steps"] if p["style"] == "text"]
    assert texto[0].startswith("1. ") and texto[1].startswith("2. ")


def test_de_una_guia_se_vuelve_a_la_lista_y_luego_al_inicio():
    nav, _ = _guia("VLC on a PC")
    nav.handle("back", STATUS, ())
    assert _vista(nav)["title"] == "How to watch"
    nav.handle("back", STATUS, ())
    assert _vista(nav)["screen"] == "home"


def test_el_inicio_nombra_los_reproductores():
    vista = _vista(menu.Nav())
    assert vista["url_label"] == "Open in mpv or VLC"


# --- the sound ------------------------------------------------------------------


def test_la_fila_de_audio_dice_si_va_el_sonido():
    filas = {f["label"]: f["value"] for f in _vista(_ajustes())["rows"]}
    assert filas["Audio"] == "Off"
    con = dict(STATUS, audio=True)
    filas = {f["label"]: f["value"] for f in _vista(_ajustes(), con)["rows"]}
    assert filas["Audio"] == "On"


def test_encender_el_audio():
    nav = _ajustes()
    _ir_a(nav, "Audio")
    nav.handle("accept", STATUS, ())
    assert _focused(_vista(nav))["label"] == "Off"
    assert _focused(_vista(nav))["current"]
    nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"audio": True})]


def test_en_tcp_no_hay_sonido_y_se_explica():
    tcp = dict(STATUS, mode="tcp")
    nav = _ajustes()
    _ir_a(nav, "Audio", tcp)
    vista = _vista(nav, tcp)
    fila = _focused(vista)
    assert not fila["enabled"] and fila["value"] == "Picture only"
    assert vista["description"] == menu.AUDIO_TCP
    assert nav.handle("accept", tcp, ()) == [("notice", menu.AUDIO_TCP, {}, "info")]


def test_cada_pantalla_dice_que_hace_cada_boton():
    pantallas = [(), ("menu",), ("menu", "accept"), ("help",)]
    for acciones in pantallas:
        nav, _ = _nav(*acciones)
        assert _vista(nav)["hints"], acciones


# --- pseudo-localization ---------------------------------------------------------
# Every visible text has to go through the translator. With a translator that
# brackets everything, any text that comes out without brackets is one that
# never got translated (except data: IPs, URLs, numbers, language names).


class _Pseudo:
    def gettext(self, msgid):
        return "⟦" + msgid + "⟧"


# Data: numbers, IPs and digits ([0-9.]), URLs, commands, button names. A word
# in lowercase is NOT data: it would be an untranslated text.
_DATOS = re.compile(
    r"^(ScreenStream|[0-9.]+|[0-9]+ kbps · [0-9]+ fps|[a-z]+://\S+|"
    r"echo x \| nc .*|mpv --.*|tools/watch\.sh .*|A|B|START|SELECT|←→|↑↓)$")


def test_todo_texto_visible_pasa_por_el_traductor():
    pseudo = i18n.Translator("en", _Pseudo())
    clients = [{"ip": "192.168.100.50"}]
    recorridos = [
        (), ("menu",), ("menu", "accept"), ("menu", "down", "accept"),
        ("menu", "down", "down", "accept"), ("menu", "down", "down", "down", "accept"),
        ("menu", "up", "accept"), ("menu", "up", "accept", "accept"),
        ("menu", "up", "accept", "down", "accept"),
        ("menu", "up", "accept", "down", "down", "accept"),
        ("menu", "up", "accept", "up", "accept"),
        ("menu", "down", "accept", "up", "accept"), ("help",), ("help", "accept"),
        ("help", "down", "accept"), ("help", "down", "down", "accept"), ("help", "up", "accept"),
        ("down", "down", "accept"),
    ]
    estados = [STATUS, dict(STATUS, state="on", bitrate_kbps=900, fps_measured=25),
               dict(STATUS, state="error", error_code="no_target", target=""),
               dict(STATUS, mode="http", client="192.168.100.215", state="on")]
    for status in estados:
        for acciones in recorridos:
            nav = menu.Nav()
            for accion in acciones:
                nav.handle(accion, status, clients)
            vista = nav.view(status, clients, pseudo, system_lang="en",
                             notice=("Saved", {}))
            for texto in _textos(vista):
                if not texto or i18n.NAMES.get(texto) or texto in i18n.NAMES.values():
                    continue
                assert "⟦" in texto or _DATOS.match(texto), \
                    "untranslated text in %r: %r" % (acciones, texto)


def test_automatico_usa_el_nombre_corto_del_idioma():
    # "Automatic (Español (Latinoamérica))" reads badly: the variant is already
    # visible in the list itself
    nav = menu.Nav()
    vista = nav.view(STATUS, (), EN, system_lang="es-419")
    items = {f["label"]: f.get("value", "") for f in vista["items"]}
    assert items["Language"] == "Automatic (Español)"
    _ir_a(nav, "Language")
    nav.handle("accept", STATUS, ())
    primera = nav.view(STATUS, (), EN, system_lang="pt-BR")["rows"][0]["label"]
    assert primera == "Automatic (Português)"


def test_el_error_de_puerto_nombra_el_puerto_que_fallo():
    vista = _vista(menu.Nav(), dict(STATUS, state="error", error_code="port_busy",
                                    port=8010, error_args={"port": 8008}))
    assert vista["message"]["text"] == "Port 8008 is already in use."


# --- RTP mode ------------------------------------------------------------------

RTP = dict(STATUS, mode="rtp")


def test_la_conexion_ofrece_rtp():
    nav = _ajustes()
    nav.handle("accept", STATUS, ())
    etiquetas = [f["label"] for f in _vista(nav)["rows"]]
    assert etiquetas[-1] == "RTP + SDP (advanced)"
    for _ in range(3):
        nav.handle("down", STATUS, ())
    assert nav.handle("accept", STATUS, ()) == [("set", {"mode": "rtp"})]


def test_la_url_rtp_es_el_sdp():
    assert menu.vlc_url(dict(RTP, console_ip="10.0.0.2")) == \
        "smb://10.0.0.2/share/screenstream/stream.sdp"


def test_en_rtp_el_destino_se_usa():
    nav, _ = _nav("menu", status=RTP)
    filas = {f["label"]: f for f in _vista(nav, RTP)["rows"]}
    assert filas["Destination"]["enabled"]
    assert filas["Destination"]["value"] == "192.168.100.215"


def test_en_rtp_el_inicio_dice_a_donde_envia():
    textos = _textos(_vista(menu.Nav(), dict(RTP, state="on")))
    assert "Sending to 192.168.100.215" in textos


def test_la_ayuda_de_rtp_explica_el_sdp():
    nav, _ = _guia("mpv on a PC", RTP)
    textos = " ".join(_textos(_vista(nav, RTP)))
    # mpv and ffplay can't open smb://: you have to copy the SDP, or use watch.sh
    assert "stream.sdp" in textos and "protocol_whitelist" in textos
    assert "Copy" in textos and "tools/watch.sh --mode rtp --host 192.168.100.212" in textos
