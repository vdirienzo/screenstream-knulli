#!/bin/bash
# Anuncia este equipo como cliente del stream de la consola.
#
# La consola solo puede enviar por UDP a una IP concreta (no puede hacer
# broadcast y el multicast no suele pasar el IGMP snooping del router).
# Este script le dice al StreamStream que lo haga a la IP de este equipo.
#
#   ./tools/announce.sh                       # usa 192.168.100.212
#   ./tools/announce.sh 192.168.1.50
#
# Tras anunciarte, abre en el reproductor:  udp://@:8008
set -euo pipefail

CONSOLE="${1:-${SCREENSTREAM_HOST:-192.168.100.212}}"
PORT="${SCREENSTREAM_DISCOVER_PORT:-8007}"

MYIP="$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1)"
[ -n "$MYIP" ] || { echo "no encuentro una IP local" >&2; exit 1; }

echo "anunciando $MYIP a la consola $CONSOLE (udp/$PORT) ..."
if command -v nc >/dev/null 2>&1; then
    echo x | nc -u -w1 "$CONSOLE" "$PORT"
elif command -v ncat >/dev/null 2>&1; then
    echo x | ncat -u -w1 "$CONSOLE" "$PORT"
else
    python3 - "$CONSOLE" "$PORT" <<'PY'
import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.sendto(b"x", (sys.argv[1], int(sys.argv[2])))
PY
fi

echo "hecho. La consola deberia cambiar el destino a $MYIP en unos segundos."
echo "Abre en el reproductor:  udp://@:8008"
