#!/usr/bin/env python3
"""ScreenStream - detector del frame ROJO para el banco de latencia.

Lee frames RGB24 crudos de stdin y anota el instante en que aparece el
primer frame completamente rojo. Ese instante es la llegada del marcador a
este equipo.

Se usa en lugar de un filtro `select` de ffmpeg porque el parser de filtros
se come un nivel de escape: las comas de la expresion parten la expresion en
trozos y el filtro falla ("Undefined constant or missing '(' in 'b,70)'").
Comprobado en ffmpeg 9.0.2. Leyendo los frames crudos no hay ambiguedad.

    ffmpeg -i <url> -f rawvideo -pix_fmt rgb24 pipe:1 | red-detector.py [marca.txt]
"""

import os
import sys
import time

WIDTH = int(os.environ.get("SCREENSTREAM_WIDTH", "640"))
HEIGHT = int(os.environ.get("SCREENSTREAM_HEIGHT", "480"))
FRAME_BYTES = WIDTH * HEIGHT * 3

# El framebuffer de la consola no entrega 255 exactos al pasar por la
# conversion de ffmpeg (mide 253), asi que se compara con tolerancia.
RED_MIN = 200
OTHER_MAX = 60


def is_red(pixel):
    return pixel[0] >= RED_MIN and pixel[1] <= OTHER_MAX and pixel[2] <= OTHER_MAX


def main(argv):
    marker_path = argv[1] if len(argv) > 1 else None
    stream = sys.stdin.buffer

    while True:
        data = stream.read(FRAME_BYTES)
        if len(data) < FRAME_BYTES:
            # fin del stream o frame incompleto: no hay marcador
            return 1
        # el marcador pinta la pantalla entera; basta mirar el primer pixel
        if is_red(data[:3]):
            ts = time.time()
            if marker_path:
                tmp = marker_path + ".tmp"
                with open(tmp, "w") as fh:
                    fh.write("%.6f\n" % ts)
                os.replace(tmp, marker_path)
            sys.stdout.write("%.6f\n" % ts)
            sys.stdout.flush()
            return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
