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
