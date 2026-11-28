#!/bin/bash
# Desinstala ScreenStream de la consola KNULLI.
#
#   ./uninstall.sh
#   SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./uninstall.sh
set -euo pipefail

HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
USER="${SCREENSTREAM_USER:-root}"
PASS="${SCREENSTREAM_PASS:-}"

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

if [ -n "$PASS" ]; then
    _ASKPASS="$(mktemp /tmp/screenstream-askpass-XXXXXX.sh)"
    printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$_ASKPASS"
    chmod 700 "$_ASKPASS"
    export SSH_ASKPASS="$_ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
    trap 'rm -f "$_ASKPASS"' EXIT
fi

ssh_script() { setsid ssh $SSH_OPTS "$USER@$HOST" 'sh -s' 2>&1 <<< "$1" | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }

say "parando el stream ..."
ssh_script '
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    cmd=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$cmd" in
        *screenstream/stream.sh*|*screenstream/discover.py*)
            kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
for p in $(pgrep -f "ffmpeg.*fbdev" 2>/dev/null); do kill -KILL "$p" 2>/dev/null; done
rm -f /var/run/screenstream.pid /var/run/screenstream.discover.pid
echo OK' | grep -q OK || die "no se pudo parar el stream"

say "borrando los ficheros ..."
ssh_script '
rm -f /userdata/screenstream/stream.sh
rm -f /userdata/screenstream/discover.py
rm -f /userdata/roms/ports/ScreenStream.sh
rm -f /userdata/roms/ports/images/ScreenStream-image.png
rm -f /userdata/roms/ports/images/ScreenStream-thumb.png
rm -f /var/run/screenstream.suspendmode
rmdir /userdata/screenstream 2>/dev/null
echo OK' | grep -q OK || die "no se pudieron borrar los ficheros"

say "hecho. La entrada ScreenStream sigue en el gamelist.xml de Ports,"
say "puedes borrarla a mano de /userdata/roms/ports/gamelist.xml"
