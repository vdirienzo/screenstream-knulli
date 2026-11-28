#!/bin/bash
# ScreenStream - lanzador de EmulationStation.
#
# Aparece en START > Ports > ScreenStream. Asegura que el daemon este vivo y
# abre la interfaz. Al salir de la interfaz (boton B) el daemon sigue
# emitting: el stream no se corta al volver al menu.
#
# Vive en la consola en: /userdata/roms/ports/ScreenStream.sh
set -u

SOCK="/var/run/screenstream.sock"
DIR="/userdata/screenstream"

if [ ! -S "$SOCK" ]; then
    setsid nohup python3 "$DIR/screencastd.py" >/tmp/screenstreamd.log 2>&1 &
    # dar tiempo al daemon a crear el socket
    i=0
    while [ ! -S "$SOCK" ] && [ "$i" -lt 20 ]; do
        sleep 0.5
        i=$((i + 1))
    done
fi

exec python3 "$DIR/ui.py"
