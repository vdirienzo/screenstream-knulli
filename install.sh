#!/bin/bash
# Instala ScreenStream en una consola KNULLI por SSH.
#
#   ./install.sh                     # usa 192.168.100.212 / root
#   SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
#   SCREENSTREAM_MODE=http ./install.sh
#
# Variables de entorno:
#   SCREENSTREAM_HOST   IP de la consola   (por defecto 192.168.100.212)
#   SCREENSTREAM_USER   usuario SSH        (por defecto root)
#   SCREENSTREAM_PASS   contrasena (si no, se usa autenticacion por clave)
#   SCREENSTREAM_MODE   udp | http | tcp   (por defecto udp)
#   SCREENSTREAM_PORT   puerto             (por defecto 8008)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
USER="${SCREENSTREAM_USER:-root}"
PASS="${SCREENSTREAM_PASS:-}"
MODO="${SCREENSTREAM_MODE:-udp}"
PUERTO="${SCREENSTREAM_PORT:-8008}"

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -f "$HERE/console/stream.sh" ] || die "no encuentro console/stream.sh (ejecuta desde la raiz del repo)"

if [ -n "$PASS" ]; then
    _ASKPASS="$(mktemp /tmp/screenstream-askpass-XXXXXX.sh)"
    printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$_ASKPASS"
    chmod 700 "$_ASKPASS"
    export SSH_ASKPASS="$_ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
    trap 'rm -f "$_ASKPASS"' EXIT
fi

ssh_do() { setsid ssh $SSH_OPTS "$USER@$HOST" "$@" </dev/null 2>&1 | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }
ssh_script() { setsid ssh $SSH_OPTS "$USER@$HOST" 'sh -s' 2>&1 <<< "$1" | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }

say "comprobando la consola en $HOST ..."
ping -c1 -W3 "$HOST" >/dev/null 2>&1 || die "no responde el ping a $HOST"
[ -z "$(ssh_do 'echo ok')" ] && die "no puedo entrar por SSH en $USER@$HOST"

say "comprobando que sea KNULLI y tenga ffmpeg ..."
ssh_script 'command -v ffmpeg >/dev/null || { echo NO_FFMPEG; exit 1; }; [ -r /dev/fb0 ] || { echo NO_FB0; exit 1; }; echo OK' | grep -q OK \
    || die "la consola no parece tener ffmpeg o /dev/fb0"

say "creando /userdata/screenstream ..."
ssh_script 'mkdir -p /userdata/screenstream /userdata/roms/ports' >/dev/null

say "subiendo los scripts ..."
for f in stream.sh discover.py; do
    setsid scp $SSH_OPTS "$HERE/console/$f" "$USER@$HOST:/userdata/screenstream/$f" </dev/null 2>&1 \
        | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
done
setsid scp $SSH_OPTS "$HERE/console/ports-ScreenStream.sh" "$USER@$HOST:/userdata/roms/ports/ScreenStream.sh" </dev/null 2>&1 \
    | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true

say "configurando (modo=$MODO puerto=$PUERTO) ..."
ssh_script "printf '%s\n' '$MODO' > /userdata/screenstream/modo
printf '%s\n' '$PUERTO' > /userdata/screenstream/puerto
[ -f /userdata/screenstream/target ] || printf '239.255.42.99\n' > /userdata/screenstream/target
chmod +x /userdata/screenstream/stream.sh /userdata/screenstream/discover.py /userdata/roms/ports/ScreenStream.sh
sh -n /userdata/screenstream/stream.sh || exit 1
bash -n /userdata/roms/ports/ScreenStream.sh || exit 1
python3 -c 'import ast,sys; ast.parse(open(\"/userdata/screenstream/discover.py\").read())' || exit 1
echo INSTALADO" | grep -q INSTALADO || die "la instalacion fallo (revisa la sintaxis de los scripts)"

IP="$(ssh_do "ip -4 addr show rename_wlan0 2>/dev/null | awk '/inet /{print \$2}' | cut -d/ -f1" | tail -1)"

printf '\n'
say "instalado. En la consola:  START > Ports > ScreenStream"
printf '\n'
printf '  En la TV (VLC):\n'
printf '    vlc --network-caching=100 --clock-synchro=0 --avcodec-threads=1 \\\n'
printf '        --drop-late-frames --skip-frames udp://@:%s\n' "$PUERTO"
printf '\n'
printf '  Alternativa (funciona desde cualquier IP, ~1 s de latencia):\n'
printf '    vlc --network-caching=100 http://%s:%s/stream.ts\n' "$IP" "$PUERTO"
printf '\n'
printf '  Para que la TV reciba por UDP (unicast a su IP), desde un PC de la red:\n'
printf '    echo x | nc -u -w1 %s 8007\n' "$IP"
printf '\n'
printf '  La consola te muestra la URL exacta en pantalla y en:\n'
printf '    smb://%s/share/screenstream/url.txt\n' "$IP"
printf '\n'
