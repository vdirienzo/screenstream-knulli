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

ssh_run() { setsid ssh $SSH_OPTS "$USER@$HOST" 'sh -s' 2>&1 <<< "$1" | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }

say "parando el daemon y el encoder ..."
ssh_run '
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    c=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$c" in
        *screenstream/screencastd.py*|*screenstream/ui.py*|*screenstream/stream.sh*|*screenstream/discover.py*|*fbdev*)
            kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
rm -f /var/run/screenstream.pid /var/run/screenstream.discover.pid /var/run/screenstream.sock
echo OK' | grep -q OK || die "no se pudo parar el daemon"

say "borrando los ficheros ..."
ssh_run '
rm -f /userdata/screenstream/sscfg.py
rm -f /userdata/screenstream/ssmetrics.py
rm -f /userdata/screenstream/ssclients.py
rm -f /userdata/screenstream/ssproto.py
rm -f /userdata/screenstream/sswifi.py
rm -f /userdata/screenstream/stream.sdp
rm -f /userdata/screenstream/screencastd.py
rm -f /userdata/screenstream/ui.py
rm -f /userdata/screenstream/layout.py
rm -f /userdata/screenstream/inputmap.py
rm -f /userdata/screenstream/ipedit.py
rm -f /userdata/screenstream/uiactions.py
rm -f /userdata/screenstream/i18n.py
rm -f /userdata/screenstream/menu.py
rm -f /userdata/screenstream/gamelist_entry.py
rm -f /userdata/screenstream/url.txt
rm -rf /userdata/screenstream/locale
rm -rf /userdata/screenstream/__pycache__
rm -f /userdata/screenstream/stream.sh
rm -f /userdata/screenstream/discover.py
rm -f /userdata/screenstream/config.json
rm -f /userdata/roms/ports/ScreenStream.sh
rm -f /userdata/roms/ports/images/ScreenStream-image.png
rm -f /userdata/roms/ports/images/ScreenStream-thumb.png
rm -f /tmp/screenstream-progress.txt
rmdir /userdata/screenstream 2>/dev/null
echo OK' | grep -q OK || die "no se pudieron borrar los ficheros"

say "hecho."
say "La entrada ScreenStream puede seguir en el gamelist.xml de Ports;"
say "borrala a mano de /userdata/roms/ports/gamelist.xml si quieres."
