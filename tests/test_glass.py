"""Tests of the glass-to-glass meter (tools/glass_painter.py, tools/glass.py).

The console paints its clock as a barcode; on the PC it's read back from the
frame the player is showing. What's tested here: that the code survives
compression (noise, blur) and that a damaged frame isn't misread.
"""

import random

import pytest

import glass_painter as gp


def _cuadro_rgb(ms, ruido=0, desenfoque=False):
    """An RGB24 640x480 frame with the console's barcode, the way the PC decodes it."""
    ancho, alto = gp.ANCHO, gp.ALTO
    img = bytearray(ancho * alto * 3)
    for y, fila in gp.filas_codigo(ms):
        for x in range(ancho):
            v = fila[x]
            img[(y * ancho + x) * 3:(y * ancho + x) * 3 + 3] = bytes((v, v, v))
    rnd = random.Random(1)
    if ruido:
        for i in range(0, len(img)):
            img[i] = max(0, min(255, img[i] + rnd.randint(-ruido, ruido)))
    if desenfoque:
        # x264 smudges the edges: a smeared edge shouldn't change the reading
        for y in range(alto):
            for x in range(1, ancho):
                i = (y * ancho + x) * 3
                img[i] = (img[i] + img[i - 3]) // 2
                img[i + 1] = img[i]
                img[i + 2] = img[i]
    return bytes(img)


@pytest.mark.parametrize("ms", [0, 1, 123456789, 2 ** 32 - 1, 0xA5A5A5A5])
def test_ida_y_vuelta(ms):
    assert gp.leer_rgb(_cuadro_rgb(ms), gp.ANCHO) == ms


def test_sobrevive_al_ruido_y_al_desenfoque():
    ms = 3141592653
    assert gp.leer_rgb(_cuadro_rgb(ms, ruido=60, desenfoque=True), gp.ANCHO) == ms


def test_un_cuadro_sin_codigo_no_se_lee():
    negro = bytes(gp.ANCHO * gp.ALTO * 3)
    assert gp.leer_rgb(negro, gp.ANCHO) is None


def test_un_codigo_danado_no_se_lee_mal():
    # if a bit and its complement don't disagree, the frame is discarded (it doesn't make up a number)
    img = bytearray(_cuadro_rgb(0x12345678))
    y = gp.Y_COMPLEMENTO + gp.ALTO_FILA // 2
    for x in range(0, gp.BLOQUE):                 # the complement's first block, inverted
        i = (y * gp.ANCHO + x) * 3
        for k in range(3):
            img[i + k] = 255 - img[i + k]
    for yy in range(gp.Y_COMPLEMENTO, gp.Y_COMPLEMENTO + gp.ALTO_FILA):
        for x in range(0, gp.BLOQUE):
            i = (yy * gp.ANCHO + x) * 3
            img[i:i + 3] = img[(gp.Y_BITS + (yy - gp.Y_COMPLEMENTO)) * gp.ANCHO * 3 + x * 3:
                               (gp.Y_BITS + (yy - gp.Y_COMPLEMENTO)) * gp.ANCHO * 3 + x * 3 + 3]
    assert gp.leer_rgb(bytes(img), gp.ANCHO) is None


def test_la_hora_se_reconstruye_cerca_de_la_del_pc():
    # the code carries the console's time in ms modulo 2^32 (it wraps every ~49 days)
    consola = 1764400000.250            # epoch s
    ms = int(consola * 1000) & 0xFFFFFFFF
    assert gp.hora_completa(ms, consola + 0.4) == pytest.approx(consola, abs=0.001)


def test_la_latencia_corrige_el_desfase_de_reloj():
    # offset = console clock - PC clock
    assert gp.latencia(t_pc=100.300, t_consola=100.100, offset=0.050) == pytest.approx(0.250)


# --- smoothness, player variants and encoder variants -----------------------

import glass  # noqa: E402


def test_fluidez_de_una_secuencia_perfecta():
    # 30 distinct frames per second, every 33.3 ms: no jitter or gaps
    llegadas = [(i / 30.0, 1000 + i * 33) for i in range(90)]
    f = glass.fluidez(llegadas)
    assert f["fps"] == pytest.approx(30, abs=0.5)
    assert f["jitter_ms"] < 1
    assert f["huecos"] == 0


def test_fluidez_cuenta_huecos_y_repetidos():
    llegadas = [(i / 30.0, 1000 + i * 33) for i in range(30)]
    llegadas += [(1.5, 1000 + 30 * 33)]                 # 0.5 s with no new frame: a stall
    llegadas += [(1.5 + 1 / 30.0, 1000 + 30 * 33)]      # the same frame again: it doesn't count
    f = glass.fluidez(llegadas)
    assert f["huecos"] == 1
    assert f["repetidos"] == 1


def test_un_receptor_con_flags_extra():
    nombre, base, extra = glass.parse_receptor("vlc-100+--clock-jitter=0+--avcodec-threads=1")
    assert base == "vlc-100" and extra == ["--clock-jitter=0", "--avcodec-threads=1"]
    argv = glass.receiver_argv(base, "udp://@:8008", "udp", "/tmp", "pw", extra=extra)
    assert argv[-1] == "udp://@:8008"
    assert "--clock-jitter=0" in argv and argv.index("--clock-jitter=0") < len(argv) - 1


def test_un_receptor_desconocido_se_rechaza():
    with pytest.raises(ValueError):
        glass.parse_receptor("winamp+--rapido")


def test_variante_de_encoder_cambia_una_opcion():
    base = ["ffmpeg", "-g", "6", "-muxdelay", "0.2", "-f", "mpegts", "udp://x"]
    argv = glass.aplicar_variante(base, {"-g": "30", "-muxdelay": "0.1"})
    assert argv == ["ffmpeg", "-g", "30", "-muxdelay", "0.1", "-f", "mpegts", "udp://x"]


def test_variante_de_encoder_anade_opciones_antes_de_la_salida():
    base = ["ffmpeg", "-i", "/dev/fb0", "-c:v", "libx264", "-f", "mpegts", "udp://x"]
    argv = glass.aplicar_variante(base, {"-threads": "4"})
    assert argv[-3:] == ["-threads", "4", "udp://x"] or argv.index("-threads") < argv.index("udp://x")
    assert argv[argv.index("-threads") + 1] == "4"


def test_variante_de_encoder_quita_una_opcion():
    base = ["ffmpeg", "-x264opts", "repeat-headers", "-f", "mpegts", "udp://x"]
    argv = glass.aplicar_variante(base, {"-x264opts": None, "-x264-params": "repeat-headers=1:intra-refresh=1"})
    assert "-x264opts" not in argv
    assert argv[argv.index("-x264-params") + 1] == "repeat-headers=1:intra-refresh=1"


# --- latency with a real game: frame matching -------------------------------------
# With the game in control of the screen the clock can't be painted: the console
# keeps a 32x24 thumbnail of each frame with its time, and the frame shown by the
# player is matched against those thumbnails.


def _miniaturas(n, t0=1000.0, paso=1 / 30.0, semilla=3):
    rnd = random.Random(semilla)
    return [(t0 + i * paso, bytes(rnd.randrange(256) for _ in range(glass.MINI))) for i in range(n)]


def test_empareja_el_frame_que_se_ve():
    ref = _miniaturas(120)
    t_consola, mini = ref[60]
    # the PC shows it 0.25 s later (on its own clock: the console runs 0.05 s ahead)
    ruido = bytes(min(255, b + 3) for b in mini)
    m = glass.emparejar(ruido, t_pc=t_consola - 0.05 + 0.25, ref=ref, offset=0.05)
    assert m is not None
    assert m == pytest.approx(t_consola)


def test_una_pantalla_quieta_no_se_empareja():
    # all frames the same (a still screen): there's no way to know which it is
    quieto = bytes(100 for _ in range(glass.MINI))
    ref = [(1000.0 + i / 30.0, quieto) for i in range(90)]
    assert glass.emparejar(quieto, t_pc=1002.0, ref=ref, offset=0.0) is None


def test_no_empareja_fuera_de_la_ventana():
    # if the frame would be more than 3 s old (or from the future) it isn't accepted
    ref = _miniaturas(200)
    t_consola, mini = ref[10]
    assert glass.emparejar(mini, t_pc=t_consola + 5.0, ref=ref, offset=0.0) is None
    assert glass.emparejar(mini, t_pc=t_consola - 0.5, ref=ref, offset=0.0) is None


def test_empareja_aunque_cambie_el_rango_de_color():
    # the console: full range (0-255); the PC: limited range (16-235) and brighter
    ref = _miniaturas(120)
    t_consola, mini = ref[45]
    otro_color = bytes(min(255, 46 + b * 219 // 255) for b in mini)
    # without normalizing the difference looks like another frame...
    assert glass.emparejar(otro_color, t_pc=t_consola + 0.3, ref=ref, offset=0.0,
                           normalizado=True) is None
    # ...normalized it's the same one
    assert glass.emparejar(otro_color, t_pc=t_consola + 0.3, ref=ref, offset=0.0) == \
        pytest.approx(t_consola)


@pytest.mark.parametrize("nombre", sorted(glass.ENCODERS))
@pytest.mark.parametrize("mode", ["udp", "http", "rtp"])
def test_cada_variante_de_encoder_se_aplica_al_comando_del_daemon(nombre, mode):
    import screencastd
    import sscfg
    base = screencastd.build_command(dict(sscfg.DEFAULT_CONFIG, mode=mode, target="10.0.0.9"),
                                     "/tmp/p", sdp_path="/tmp/s.sdp")
    argv = glass.aplicar_variante(base, glass.ENCODERS[nombre])
    assert argv[0] == "ffmpeg" and argv[-1] == base[-1]       # the output stays last
    for opcion, valor in glass.ENCODERS[nombre].items():
        if valor is None:
            assert opcion not in argv
        else:
            assert argv[argv.index(opcion) + 1] == valor


def test_antes_vuelve_al_pipeline_sin_afinar():
    import screencastd
    import sscfg
    argv = glass.aplicar_variante(screencastd.build_command(sscfg.DEFAULT_CONFIG, "/tmp/p"),
                                  glass.ENCODERS["antes"])
    assert argv[argv.index("-vf") + 1] == "fps=30,format=yuv420p"
    assert argv[argv.index("-g") + 1] == "6"
    assert not {"-intra-refresh", "-maxrate", "-bufsize"} & set(argv)


def test_el_emparejado_con_numpy_da_lo_mismo_que_el_de_referencia():
    ref = _miniaturas(150, semilla=7)
    rnd = random.Random(9)
    tabla = glass.preparar_ref(ref)
    for k in (20, 75, 140):
        t_c, mini = ref[k]
        visto = bytes(max(0, min(255, b + rnd.randint(-10, 10))) for b in mini)
        t_pc = t_c + 0.2
        assert glass.emparejar_rapido(visto, t_pc, tabla, offset=0.0) == \
            glass.emparejar(visto, t_pc, ref, offset=0.0)


def test_las_miniaturas_son_de_64x48():
    # 32x24 (20x20 px blocks) averaged away the small sprites: adjacent frames of the game
    # came out the same and many didn't match
    assert (glass.MINI_W, glass.MINI_H) == (64, 48)


def test_el_sdp_del_medidor_incluye_el_sonido_si_la_consola_lo_envia():
    # if the console sends sound (RTP: a second session), the player has to see it
    # in the SDP, as with the console's own stream.sdp
    assert "--audio" not in glass.sdp_argv("10.0.0.2", 8008, audio=False)
    argv = glass.sdp_argv("10.0.0.2", 8008, audio=True)
    assert argv[-1] == "--audio" and "--print-sdp" in argv and "8008" in argv
