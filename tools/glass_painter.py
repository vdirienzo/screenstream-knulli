#!/usr/bin/env python3
"""ScreenStream - the console's clock as a barcode (glass-to-glass meter).

On the CONSOLE (with EmulationStation stopped so it doesn't paint over it):

    python3 glass_painter.py --seconds 120 --fps 30

paints into /dev/fb0, at 30 Hz, the console clock in ms (modulo 2^32) as 32
black/white blocks of 20x40 px, and under it their complement (so that a frame
smudged by compression is discarded instead of misread). Below, a band of
blocks of random grays scrolls down: the stream has motion like a game, not a
still screen.

On the PC the same file reads the code back (leer_rgb) from the frame the
player is showing: latency = PC time - console time in the frame, corrected
by the clock offset.

Standard library only (it runs on the console's Python 3.12).
"""

import argparse
import fcntl
import os
import random
import struct
import time

ANCHO, ALTO = 640, 480
BITS = 32
BLOQUE = ANCHO // BITS          # 20 px per bit
ALTO_FILA = 40
Y_BITS = 120
Y_COMPLEMENTO = Y_BITS + ALTO_FILA
Y_RUIDO = 240                   # from here down, the band with motion
ALTO_BANDA = 32
MASCARA = 0xFFFFFFFF


def _bits(ms):
    return [(ms >> (BITS - 1 - i)) & 1 for i in range(BITS)]


def _linea_gris(bits):
    return bytes(v for b in bits for v in [255 if b else 0] * BLOQUE)


def filas_codigo(ms):
    """(y, gray line of 640 values) of the whole code: bits and complement."""
    bits = _bits(ms & MASCARA)
    a = _linea_gris(bits)
    b = _linea_gris([1 - x for x in bits])
    return [(Y_BITS + i, a) for i in range(ALTO_FILA)] + \
           [(Y_COMPLEMENTO + i, b) for i in range(ALTO_FILA)]


def _muestra(rgb, ancho, x, y, r=3):
    """Average luminance of a (2r+1)^2 square: the block's center, away from the edges."""
    total = n = 0
    for yy in range(y - r, y + r + 1):
        base = yy * ancho * 3
        for xx in range(x - r, x + r + 1):
            i = base + xx * 3
            total += rgb[i] + rgb[i + 1] + rgb[i + 2]
            n += 3
    return total / n


def leer_rgb(rgb, ancho=ANCHO):
    """The ms of the code in an RGB24 frame, or None if it isn't there or comes out damaged."""
    if len(rgb) < ancho * (Y_COMPLEMENTO + ALTO_FILA) * 3:
        return None
    ms = 0
    for i in range(BITS):
        x = i * BLOQUE + BLOQUE // 2
        v = _muestra(rgb, ancho, x, Y_BITS + ALTO_FILA // 2)
        c = _muestra(rgb, ancho, x, Y_COMPLEMENTO + ALTO_FILA // 2)
        # each bit has to be clearly white or black, and its complement the opposite
        if abs(v - 128) < 50 or abs(c - 128) < 50 or (v > 128) == (c > 128):
            return None
        ms = (ms << 1) | (1 if v > 128 else 0)
    return ms


def hora_completa(ms, t_pc):
    """Rebuilds the console's epoch time from its 32 bits, the closest to t_pc."""
    vueltas = round((t_pc * 1000 - ms) / float(MASCARA + 1))
    return (ms + vueltas * (MASCARA + 1)) / 1000.0


def latencia(t_pc, t_consola, offset):
    """offset = console clock - PC clock."""
    return t_pc - t_consola + offset


# --- painting on the console ------------------------------------------------------

def _bgra(gris_linea):
    return b"".join(bytes((v, v, v, 255)) for v in gris_linea)


def _geometria(fd):
    var = fcntl.ioctl(fd, 0x4600, bytes(160))
    xres, yres, xvirt, yvirt = struct.unpack_from("4I", var)
    fix = fcntl.ioctl(fd, 0x4602, bytes(80))
    linea = struct.unpack_from("I", fix, 48)[0]
    return xres, yres, max(1, yvirt // yres), linea


def pintar(segundos, fps, fb="/dev/fb0"):
    fd = os.open(fb, os.O_RDWR)
    xres, yres, paginas, linea = _geometria(fd)
    if xres != ANCHO or yres != ALTO:
        raise SystemExit("unexpected framebuffer: %dx%d" % (xres, yres))
    negro = bytes((0, 0, 0, 255)) * ANCHO
    for p in range(paginas):                       # both pages: one of them is visible
        os.pwrite(fd, negro * ALTO, p * ALTO * linea)
    rnd = random.Random()
    fin = time.time() + segundos
    n = 0
    periodo = 1.0 / fps
    siguiente = time.time()
    while time.time() < fin:
        t = time.time()
        bits = _bits(int(t * 1000) & MASCARA)
        fila_bits = _bgra(_linea_gris(bits)) * ALTO_FILA
        fila_comp = _bgra(_linea_gris([1 - x for x in bits])) * ALTO_FILA
        # the band with motion: blocks of random grays, scrolling down
        banda = b"".join(bytes((g, g, g, 255)) * 32 for g in
                         (rnd.randrange(256) for _ in range(ANCHO // 32))) * ALTO_BANDA
        y_banda = Y_RUIDO + (n * ALTO_BANDA) % (ALTO - Y_RUIDO - ALTO_BANDA)
        for p in range(paginas):
            base = p * ALTO * linea
            os.pwrite(fd, fila_bits, base + Y_BITS * linea)
            os.pwrite(fd, fila_comp, base + Y_COMPLEMENTO * linea)
            os.pwrite(fd, banda, base + y_banda * linea)
        n += 1
        siguiente += periodo
        espera = siguiente - time.time()
        if espera > 0:
            time.sleep(espera)
        else:
            siguiente = time.time()
    os.close(fd)
    return n


def main():
    ap = argparse.ArgumentParser(description="paints the console's clock into fb0")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--fps", type=float, default=30)
    a = ap.parse_args()
    n = pintar(a.seconds, a.fps)
    print("frames painted: %d (%.1f fps)" % (n, n / a.seconds))


if __name__ == "__main__":
    main()
