#!/bin/bash
# Mide la latencia real del stream (consola -> TV) con un marcador de color.
#
#   ./tools/measure-latency.sh                       # udp, 192.168.100.212:8008
#   ./tools/measure-latency.sh udp  192.168.1.50 8008
#   ./tools/measure-latency.sh http 192.168.1.50 8008
#
# Metodo: la consola pinta un frame ROJO en el framebuffer y anota la hora.
# El cliente graba el stream y detecta el primer frame rojo; la diferencia
# entre ambas marcas es la latencia. Es a prueba de artefactos: no depende de
# los timestamps del contenedor (MPEG-TS) ni del buffer del demuxer.
#
# AVISO: para que el frame rojo no se sobrescriba hay que parar EmulationStation
# unos segundos. El script lo reinicia al terminar.
set -euo pipefail

MODO="${1:-udp}"
HOST="${2:-${SCREENSTREAM_HOST:-192.168.100.212}}"
PUERTO="${3:-${SCREENSTREAM_PORT:-8008}}"
PASS="${SCREENSTREAM_PASS:-}"
WORK="${SCREENSTREAM_WORK:-/tmp/screenstream-latency}"

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no"
say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

case "$MODO" in
  udp)  URL="udp://@:$PUERTO" ;;
  http) URL="http://$HOST:$PUERTO/stream.ts" ;;
  tcp)  URL="tcp://$HOST:$PUERTO" ;;
  *)    die "modo '$MODO' no valido (udp|http|tcp)" ;;
esac

if [ -n "$PASS" ]; then
    _ASKPASS="$(mktemp /tmp/screenstream-askpass-XXXXXX.sh)"
    printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$_ASKPASS"
    chmod 700 "$_ASKPASS"
    export SSH_ASKPASS="$_ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
    trap 'rm -f "$_ASKPASS"' EXIT
fi

ssh_script() { setsid ssh $SSH_OPTS "root@$HOST" 'sh -s' 2>&1 <<< "$1" | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }

command -v ffmpeg >/dev/null || die "necesito ffmpeg en el cliente"

say "midiendo el desfase de reloj entre la consola y este equipo ..."
PING=$(ping -c5 -i0.2 -W2 "$HOST" 2>/dev/null | tail -1 | grep -oE "=[0-9.]+/[0-9.]+" | cut -d/ -f2 | tr -d '/' || echo 0)
OFFSET=$(python3 - "$PING" <<'PY'
import sys
try:
    print("%.3f" % (float(sys.argv[1]) / 2.0))
except Exception:
    print("0")
PY
)
say "  RTT ${PING} ms  ->  desfase de reloj estimado ${OFFSET} s"

rm -rf "$WORK"; mkdir -p "$WORK"

say "arrancando la captura en el cliente (filtro de frames rojos) ..."
nohup ffmpeg -y -hide_banner -loglevel error \
    -i "$URL" -vf "format=rgb24,select='gt(r\,220)*lt(g\,70)*lt(b\,70)'" \
    -fps_mode passthrough -f image2 "$WORK/red-%03d.png" >/dev/null 2>&1 &
CAP_PID=$!
sleep 6

say "marcando en rojo el framebuffer de la consola ..."
T0=$(ssh_script '
pkill -f emulationstation 2>/dev/null
sleep 2
T0=$(date +%s.%3N)
python3 -c "import sys; sys.stdout.buffer.write(bytes([0,0,255,255])*(640*960))" > /dev/fb0
setsid nohup sh -c "/etc/init.d/S31emulationstation restart" >/dev/null 2>&1 &
echo "$T0"' | tail -1)
[ -n "$T0" ] || die "no consegui la marca de tiempo de la consola"
say "  la consola marco el rojo a $T0"

say "esperando a que llegue ..."
for i in $(seq 1 20); do
    [ -n "$(ls -A "$WORK"/red-*.png 2>/dev/null | head -1)" ] && break
    sleep 1
done

sleep 2
kill $CAP_PID 2>/dev/null || true
FIRST="$(ls -1 "$WORK"/red-*.png 2>/dev/null | head -1)"
[ -n "$FIRST" ] || die "el frame rojo no llego (revisa la red, el firewall y el modo)"

MTIME=$(stat -c %Y.%y "$FIRST" 2>/dev/null | awk '{print $1}')
MTIME=$(python3 -c "import os,sys; print('%.3f' % os.stat(sys.argv[1]).st_mtime)" "$FIRST")

say "calculando ..."
python3 - "$T0" "$MTIME" "$OFFSET" <<'PY'
import sys
t0, mt, off = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
lat = (mt - off) - t0
print("\n  latencia total (captura -> frame en el cliente): %.2f s" % lat)
print("  (incluye el buffer del demuxer/reproductor del cliente)")
PY

rm -rf "$WORK"
say "hecho. EmulationStation se ha reiniciado."
