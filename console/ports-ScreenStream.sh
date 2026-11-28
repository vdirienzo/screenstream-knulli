#!/bin/bash
# ScreenStream - enciende/apaga el streaming de la pantalla de la consola
#                hacia la TV o el monitor, por WiFi.
#
# Aparece en el menu de EmulationStation:  START > Ports > ScreenStream
# Lanzarlo ENCIENDE el stream; lanzarlo otra vez lo APAGA.
#
# En la consola vive en:  /userdata/roms/ports/ScreenStream.sh
#
# Configuracion (en la consola):
#   /userdata/screenstream/modo    -> udp | http | tcp      (por defecto udp)
#   /userdata/screenstream/target  -> IP de destino (udp)
#   /userdata/screenstream/puerto  -> puerto               (por defecto 8008)

VPIDF=/var/run/screenstream.pid
VENG=/userdata/screenstream/stream.sh
VDISC=/userdata/screenstream/discover.py
OUTDIR=/userdata/screenstream
SUSPEND_PREV="/var/run/screenstream.suspendmode"

MODO="$(tr -d '[:space:]' < "$OUTDIR/modo" 2>/dev/null)"
[ -z "$MODO" ] && MODO="udp"
PUERTO="$(tr -d '[:space:]' < "$OUTDIR/puerto" 2>/dev/null)"
[ -z "$PUERTO" ] && PUERTO="8008"

IP=$(ip -4 addr show rename_wlan0 2>/dev/null | awk '/inet /{print $2}' | cut -d/ -f1)
TARGET="$(tr -d '[:space:]' < "$OUTDIR/target" 2>/dev/null)"

# --- helpers ---------------------------------------------------------------
# Se buscan los procesos leyendo /proc y no con pgrep -f: el patron puede
# aparecer en la propia linea de comandos y el proceso se mataria a si mismo.
_pids_matching() {
    local needle="$1" p
    for p in /proc/[0-9]*; do
        [ -r "$p/cmdline" ] || continue
        if tr '\0' ' ' < "$p/cmdline" 2>/dev/null | grep -q "$needle"; then
            echo "${p#/proc/}"
        fi
    done
}
stream_pids()   { _pids_matching "screenstream/stream.sh"; }
discover_pids() { _pids_matching "screenstream/discover.py"; }
orphan_pids()   { pgrep -f "ffmpeg.*fbdev" 2>/dev/null; pgrep -f "ffmpeg.*udp://" 2>/dev/null; }
port_busy()     { ss -lnt 2>/dev/null | grep -q ":${PUERTO}[[:space:]]"; }

stop_all() {
    for pid in $(stream_pids) $(discover_pids); do
        kill -TERM -"$pid" 2>/dev/null; kill -TERM "$pid" 2>/dev/null
    done
    sleep 2
    for pid in $(stream_pids) $(discover_pids) $(orphan_pids); do
        kill -KILL -"$pid" 2>/dev/null; kill -KILL "$pid" 2>/dev/null
    done
    sleep 1
    rm -f "$VPIDF"
}

# La VT de Linux no se ve en el LCD de estos dispositivos (no hay fbcon), asi
# que el feedback real va a un fichero. Se puede leer por SMB:
#   smb://<IP_CONSOLA>/share/screenstream/url.txt
feedback() {
    mkdir -p "$OUTDIR"
    printf '%b' "$1" > "$OUTDIR/url.txt"
    printf '\033c' >/dev/tty0 2>/dev/null
    printf '%b' "$1" >/dev/tty0 2>/dev/null
}

# --- alternar -------------------------------------------------------------
if [ -n "$(stream_pids)" ] || port_busy || [ -n "$(orphan_pids)" ]; then
    stop_all
    # restaurar la politica de suspension original
    if [ -f "$SUSPEND_PREV" ]; then
        knulli-settings-set system.batterysaver.extendedmode "$(cat "$SUSPEND_PREV")" 2>/dev/null
        rm -f "$SUSPEND_PREV"
    fi
    feedback "===== SCREENSTREAM =====\n\n  STREAM DETENIDO\n"
else
    # evita que la consola se suspenda y corte el stream a los 15 min
    knulli-settings-get system.batterysaver.extendedmode > "$SUSPEND_PREV" 2>/dev/null
    knulli-settings-set system.batterysaver.extendedmode none 2>/dev/null

    setsid nohup sh "$VENG" "$MODO" "$PUERTO" </dev/null >/tmp/screenstream.log 2>&1 &
    [ -f "$VDISC" ] && setsid nohup python3 "$VDISC" >/tmp/discover.log 2>&1 &
    sleep 3

    if [ -n "$(stream_pids)" ]; then
        # Flags de VLC para baja latencia en streams en vivo:
        #   --network-caching  buffer de red (default 1000 ms -> 100 ms)
        #   --clock-synchro=0 la sincronizacion de reloj mete tirones en vivo
        #   --avcodec-threads=1 el frame threading retiene 2 x n_threads frames
        VLCOPT="--network-caching=100 --clock-synchro=0 --avcodec-threads=1 --drop-late-frames --skip-frames"
        case "$MODO" in
          udp)
            if [ "${TARGET#239.}" != "$TARGET" ]; then
                CMD="vlc ${VLCOPT} udp://@${TARGET}:${PUERTO}"
            else
                CMD="vlc ${VLCOPT} udp://@:${PUERTO}"
            fi
            ;;
          http) CMD="vlc ${VLCOPT} http://${IP}:${PUERTO}/stream.ts" ;;
          tcp)  CMD="vlc ${VLCOPT} tcp://${IP}:${PUERTO}" ;;
          *)    CMD="?" ;;
        esac
        feedback "===== SCREENSTREAM =====\n\n  STREAM ACTIVO (${MODO})\n\n  En la TV:\n  ${CMD}\n\n  Alternativa (funciona desde cualquier IP):\n  vlc ${VLCOPT} http://${IP}:${PUERTO}/stream.ts\n"
    else
        feedback "===== SCREENSTREAM =====\n\n  ERROR - ver /tmp/screenstream.log\n"
    fi
fi

sleep 4
exit 0
