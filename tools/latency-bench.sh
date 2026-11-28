#!/bin/bash
# ScreenStream - banco de pruebas de latencia
#
# Mide la latencia real (framebuffer -> frame en el cliente) de varias
# configuraciones del encoder. Usa un marcador de color puro pintado en el
# framebuffer: es a prueba de artefactos, no depende de los timestamps del
# contenedor MPEG-TS ni del buffer del demuxer del cliente.
#
#   ./latency-bench.sh --host 192.168.100.212
#   ./latency-bench.sh --dry-run        # solo lista las variantes
#
# Requisitos: ffmpeg y python3 en el cliente; ffmpeg, python3 y SSH en la consola.
set -uo pipefail

HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
PORT="${SCREENSTREAM_PORT:-8008}"
MODE="${SCREENSTREAM_MODE:-udp}"
VARIANTS="gop4,gop6,gop12,realtimeoff_gop6,superfast_gop6,fps24_gop6"
DRY_RUN=0
JSON_OUT=""
WORK="$(mktemp -d)"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DETECTOR="$REPO/tools/red-detector.py"
SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no"

die() { echo "latency-bench: $*" >&2; exit 1; }

cleanup() { rm -rf "$WORK"; }
trap cleanup EXIT

usage() {
    cat <<'EOF'
uso: latency-bench.sh [opciones]

  --host IP        consola KNULLI           (por defecto 192.168.100.212)
  --port P         puerto del stream        (por defecto 8008)
  --mode MODO      udp | http | tcp         (por defecto udp)
  --variants LIST  variantes separadas por comas (por defecto
                   gop4,gop6,gop12,realtimeoff_gop6,superfast_gop6,fps24)
  --json RUTA      volca los resultados en JSON
  --dry-run        solo lista las variantes, no toca la consola

Variantes admitidas: gop<N>, realtimeoff_gop<N>, superfast_gop<N>, fps<N>_gop6
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --host)     HOST="${2:?falta el valor de --host}"; shift 2 ;;
        --port)     PORT="${2:?falta el valor de --port}"; shift 2 ;;
        --mode)     MODE="${2:?falta el valor de --mode}"; shift 2 ;;
        --variants) VARIANTS="${2:?falta el valor de --variants}"; shift 2 ;;
        --json)     JSON_OUT="${2:?falta el valor de --json}"; shift 2 ;;
        --dry-run)  DRY_RUN=1; shift ;;
        -h|--help)  usage; exit 0 ;;
        *)          echo "latency-bench: opción desconocida: $1" >&2; usage >&2; exit 2 ;;
    esac
done

case "$MODE" in udp|http|tcp) ;; *) die "modo inválido: $MODE" ;; esac

# --- validación de variantes -------------------------------------------------
is_valid_variant() {
    [[ "$1" =~ ^(realtimeoff_)?(superfast_)?(fps[0-9]+_)?gop[0-9]+$ ]]
}

VARIANT_LIST=()
IFS=',' read -r -a _raw <<< "$VARIANTS"
for v in "${_raw[@]}"; do
    v="$(echo "$v" | tr -d '[:space:]')"
    [ -z "$v" ] && continue
    if ! is_valid_variant "$v"; then
        echo "latency-bench: variante desconocida: $v" >&2
        echo "latency-bench: válidas: gop<N> realtimeoff_gop<N> superfast_gop<N> fps<N>_gop6" >&2
        exit 2
    fi
    VARIANT_LIST+=("$v")
done
[ "${#VARIANT_LIST[@]}" -gt 0 ] || die "no hay variantes que medir"

variant_gop()      { echo "$1" | sed -n 's/.*gop\([0-9]\{1,\}\).*/\1/p'; }
variant_preset()   { case "$1" in superfast_*) echo superfast ;; *) echo ultrafast ;; esac; }
variant_fps()      { local n; n="$(echo "$1" | sed -n 's/^fps\([0-9]\{1,\}\).*/\1/p')"; [ -n "$n" ] && echo "$n" || echo 30; }
variant_realtime() { case "$1" in realtimeoff_*) echo off ;; *) echo on ;; esac; }

# --- modo dry-run: solo la tabla ---------------------------------------------
if [ "$DRY_RUN" -eq 1 ]; then
    echo "variante latencia_s bitrate_kbps fps"
    for v in "${VARIANT_LIST[@]}"; do
        echo "$v - - -"
    done
    exit 0
fi

# --- 준비: SSH, IP local, desfase de reloj -----------------------------------
if [ -n "${SCREENSTREAM_PASS:-}" ]; then
    _ASKPASS="$(mktemp /tmp/latency-bench-askpass-XXXXXX.sh)"
    printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$SCREENSTREAM_PASS" > "$_ASKPASS"
    chmod 700 "$_ASKPASS"
    export SSH_ASKPASS="$_ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
    trap 'rm -f "$_ASKPASS"; cleanup' EXIT
fi

ssh_do() {
    setsid ssh $SSH_OPTS "root@$HOST" "$@" </dev/null 2>&1 \
        | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
}
ssh_script() {
    setsid ssh $SSH_OPTS "root@$HOST" 'sh -s' 2>&1 <<< "$1" \
        | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
}

MYIP="$(ip route get "$HOST" 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)"
[ -n "$MYIP" ] || die "no encuentro la IP local hacia $HOST"

RTT="$(ping -c5 -i0.2 -W2 "$HOST" 2>/dev/null | sed -n 's|.*= \([0-9.]*\)/[0-9.]*.*|\1|p' | head -1)"

# Desfase de reloj (consola - este equipo). El ping NO sirve: usa solo el reloj
# del emisor. Se mide con una sonda por SSH: la consola dice que hora es y se
# compara con la media del instante de ida y vuelta.
_pc_before="$(date +%s.%3N)"
_con_t="$(ssh_do "date +%s.%3N" | tail -1)"
_pc_after="$(date +%s.%3N)"
OFFSET="$(python3 -c "
try:
    print('%.3f' % (float('${_con_t}') - (float('${_pc_before}') + float('${_pc_after}')) / 2))
except Exception:
    print('0')
" 2>/dev/null || echo 0)"

case "$MODE" in
    udp)  URL="udp://@:${PORT}" ;;
    http) URL="http://${HOST}:${PORT}/stream.ts" ;;
    tcp)  URL="tcp://${HOST}:${PORT}" ;;
esac

echo "# consola   : $HOST:$PORT ($MODE)"
echo "# cliente   : $MYIP  ->  $URL"
echo "# desfase de reloj estimado: ${OFFSET}s (RTT ${RTT:-0}ms)"
echo

# --- scripts que se dejan en la consola --------------------------------------
KILL_STREAM='
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    c=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$c" in
        *"screenstream/stream.sh"*) kill -KILL "${p#/proc/}" 2>/dev/null ;;
        *"fbdev -framerate"*)      kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
'

# Mata SOLO el encoder de la variante (el supervisor del stream de produccion
# ya esta parado): si no, se acumulan dos emisores al mismo destino UDP, el
# demuxer del cliente no resincroniza y el marcador nunca llega.
KILL_VARIANT='
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    c=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$c" in
        *"bench-run.sh"*)      kill -KILL "${p#/proc/}" 2>/dev/null ;;
        *"fbdev -framerate"*)  kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
'

MARKER='
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    c=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$c" in
        *emulationstation*) kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
sleep 2
T0=$(date +%s.%3N)
python3 -c "import sys; sys.stdout.buffer.write(bytes([0,0,255,255])*(640*960))" > /dev/fb0
setsid nohup sh -c "/etc/init.d/S31emulationstation restart" >/dev/null 2>&1 &
echo "$T0"
'

# Habla con el daemon por su socket: asi el banco puede parar y arrancar el
# stream de produccion sin depender de ficheros que ya no existen.
CTL='#!/usr/bin/env python3
import json, socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(10)
s.connect("/var/run/screenstream.sock")
s.sendall((json.dumps({"cmd": sys.argv[1]}) + "\n").encode())
try:
    print(s.recv(4096).decode("utf-8", "replace").strip())
except OSError:
    pass
'

RUNNER='#!/bin/sh
# bench-run.sh GOP PRESET FPS REALTIME MODE PORT TARGET
GOP="$1"; PRESET="$2"; FPS="$3"; RT="$4"; MODE="$5"; PORT="$6"; TARGET="$7"
FILT="settb=AVTB,setpts=N/${FPS}/TB"
[ "$RT" = "on" ] && FILT="${FILT},realtime"
FILT="${FILT},fps=${FPS},format=yuv420p"
case "$MODE" in
    udp)  OUT="-f mpegts udp://${TARGET}:${PORT}?pkt_size=1316&flush_packets=1" ;;
    http) OUT="-listen 1 -f mpegts http://0.0.0.0:${PORT}/stream.ts" ;;
    tcp)  OUT="-listen 1 -f h264 tcp://0.0.0.0:${PORT}?listen=1" ;;
    *) echo "modo invalido" >&2; exit 2 ;;
esac
rm -f /tmp/bench-progress.txt
exec ffmpeg -hide_banner -loglevel error \
    -f fbdev -framerate "${FPS}" -i /dev/fb0 -vf "${FILT}" \
    -c:v libx264 -preset "${PRESET}" -tune zerolatency -bf 0 -g "${GOP}" -r "${FPS}" \
    -x264opts repeat-headers \
    -profile:v baseline -pix_fmt yuv420p \
    -flush_packets 1 -muxdelay 0 -muxpreload 0 \
    -progress /tmp/bench-progress.txt \
    ${OUT}
'

echo "# parando el stream de produccion ..."
ssh_script "$KILL_STREAM" >/dev/null
sleep 2

ssh_script "cat > /tmp/bench-run.sh <<'BENCHRUNNER_EOF'
$RUNNER
BENCHRUNNER_EOF
cat > /tmp/bench-ctl.py <<'BENCHCTL_EOF'
$CTL
BENCHCTL_EOF
chmod +x /tmp/bench-run.sh /tmp/bench-ctl.py" >/dev/null

# el stream de produccion se para (el daemon no lo relanza solo: el usuario
# lo ha parado) para que no compita con el encoder de la variante
ssh_do "python3 /tmp/bench-ctl.py stop" >/dev/null

# --- medición ---------------------------------------------------------------
RESULTS=()

measure_variant() {
    local v="$1" gop="$2" preset="$3" fps="$4" rt="$5"
    local t0 i lat br fpsm raw arrival

    printf "%-22s " "$v"

    rm -f "$WORK/marker.txt" "$WORK/cap.err"
    # Una captura anterior puede seguir sujetando el puerto: si no se mata,
    # el nuevo ffmpeg falla con "bind failed: Address already in use" y se
    # queda sin datos (y el marcador nunca llega). Se mata por puerto (exacto)
    # y por linea de comandos (por si el proceso no tiene nombre legible).
    for pid in $(ss -ulnp 2>/dev/null | grep ":$PORT " | grep -oE "pid=[0-9]+" | cut -d= -f2 | sort -u); do
        kill -KILL "$pid" 2>/dev/null
    done
    for p in /proc/[0-9]*; do
        [ -r "$p/cmdline" ] || continue
        c="$(tr '\0' ' ' < "$p/cmdline" 2>/dev/null)"
        case "$c" in
            *"udp://@:$PORT"*|*"http://$HOST:$PORT"*|*"tcp://$HOST:$PORT"*)
                kill -KILL "${p#/proc/}" 2>/dev/null ;;
        esac
    done
    sleep 1

    ssh_do "setsid nohup /tmp/bench-run.sh '$gop' '$preset' '$fps' '$rt' '$MODE' '$PORT' '$MYIP' >/tmp/bench.log 2>&1 &" >/dev/null
    sleep 4

    # El emisor arranca primero (en http/tcp el cliente se conectaria
    # antes y obtendria un "connection refused"), y el detector se conecta
    # despues. Con repeat-headers el receptor resincroniza en el siguiente
    # keyframe aunque se pierda el SPS/PPS inicial.
    #
    # El detector lee frames RGB24 crudos: el filtro `select` de ffmpeg no
    # sirve porque el parser se come un nivel de escape y parte la expresion.
    setsid bash -c "ffmpeg -y -hide_banner -loglevel warning -i '$URL' \
        -f rawvideo -pix_fmt rgb24 pipe:1 2>'$WORK/cap.err' \
        | python3 '$DETECTOR' '$WORK/marker.txt' >'$WORK/det.out' 2>&1" &
    local cap=$!
    sleep 3

    t0="$(ssh_script "$MARKER" | tail -1)"
    if [ -z "$t0" ]; then
        kill -TERM -"$cap" 2>/dev/null; kill "$cap" 2>/dev/null
        echo "ERROR (no se pudo marcar)"
        RESULTS+=("$v|ERROR|0|0")
        ssh_script "$KILL_VARIANT" >/dev/null
        return 1
    fi

    for i in $(seq 1 20); do
        [ -s "$WORK/marker.txt" ] && break
        sleep 1
    done
    kill -TERM -"$cap" 2>/dev/null; kill "$cap" 2>/dev/null; wait "$cap" 2>/dev/null

    if [ ! -s "$WORK/marker.txt" ]; then
        echo "ERROR (el marcador no llego)"
        if grep -q "bind failed" "$WORK/cap.err" 2>/dev/null; then
            echo "  la captura no pudo abrir el puerto $PORT (ya en uso)"
        fi
        if [ -n "${SCREENSTREAM_DEBUG:-}" ]; then
            echo "  --- stderr de la captura ---"; sed -n '1,6p' "$WORK/cap.err" 2>/dev/null
            echo "  --- salida del detector ---"; sed -n '1,4p' "$WORK/det.out" 2>/dev/null
            echo "  --- color del fb0 tras el marcador ---"
            ssh_do "ffmpeg -hide_banner -loglevel error -f fbdev -framerate 30 -i /dev/fb0 -frames:v 1 -vf scale=1:1 -f rawvideo -pix_fmt rgb24 - 2>/dev/null | od -An -tu1 | head -1"
            echo "  --- TX de la consola ---"
            ssh_do "cat /sys/class/net/wlan0/statistics/tx_bytes 2>/dev/null || cat /sys/class/net/rename_wlan0/statistics/tx_bytes"
        fi
        RESULTS+=("$v|ERROR|0|0")
        ssh_script "$KILL_VARIANT" >/dev/null
        return 1
    fi

    arrival="$(cat "$WORK/marker.txt")"
    # T0 viene del reloj de la consola y el arrival del reloj de este equipo.
    # OFFSET = reloj_consola - reloj_cliente, asi que:
    #   latencia = arrival - T0 + OFFSET
    lat="$(python3 -c "print('%.3f' % (float('$arrival') - float('$t0') + float('$OFFSET')))")"

    raw="$(ssh_do "cat /tmp/bench-progress.txt 2>/dev/null")"
    br="$(printf '%s\n' "$raw" | python3 -c "
import sys
d = {}
for l in sys.stdin:
    k, _, v = l.partition('=')
    d[k.strip()] = v.strip()
b = d.get('bitrate', '')
print(b[:-8] if b.endswith('kbits/s') else '0')
")"
    fpsm="$(printf '%s\n' "$raw" | python3 -c "
import sys
d = {}
for l in sys.stdin:
    k, _, v = l.partition('=')
    d[k.strip()] = v.strip()
print(d.get('fps', '0'))
")"

    echo "lat=${lat}s  bitrate=${br}kbps  fps=${fpsm}"
    RESULTS+=("$v|$lat|$br|$fpsm")
    ssh_script "$KILL_VARIANT" >/dev/null
    sleep 1
    return 0
}

echo "variante                resultado"
echo "-------------------------------------------------------"
for v in "${VARIANT_LIST[@]}"; do
    measure_variant "$v" "$(variant_gop "$v")" "$(variant_preset "$v")" \
                    "$(variant_fps "$v")" "$(variant_realtime "$v")"
done

# --- restaurar el stream de produccion --------------------------------------
echo
echo "# restaurando el stream de produccion ..."
ssh_do "python3 /tmp/bench-ctl.py start" >/dev/null

# --- tabla y json -----------------------------------------------------------
echo
echo "variante latencia_s bitrate_kbps fps"
for r in "${RESULTS[@]}"; do
    IFS='|' read -r n l b f <<< "$r"
    printf "%s %s %s %s\n" "$n" "$l" "$b" "$f"
done

if [ -n "$JSON_OUT" ]; then
    printf '%s\n' "${RESULTS[@]}" | python3 -c "
import json, sys
out = []
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    n, l, b, f = line.split('|')
    try:
        lat = float(l)
    except ValueError:
        lat = None
    out.append({'variante': n, 'latencia_s': lat,
                'bitrate_kbps': float(b) if b not in ('', '0') else None,
                'fps': float(f) if f not in ('', '0') else None})
json.dump(out, open(sys.argv[1], 'w'), indent=2)
" "$JSON_OUT"
    echo "# json escrito en $JSON_OUT"
fi
