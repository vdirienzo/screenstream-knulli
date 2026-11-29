#!/bin/bash
# Instala ScreenStream en una consola KNULLI por SSH.
#
#   ./install.sh
#   SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
#   SCREENSTREAM_MODE=http ./install.sh
#
# Variables de entorno:
#   SCREENSTREAM_HOST   IP de la consola           (por defecto 192.168.100.212)
#   SCREENSTREAM_USER   usuario SSH                (por defecto root)
#   SCREENSTREAM_PASS   contrasena; si no, se usa autenticacion por clave
#   SCREENSTREAM_MODE   udp | http | tcp | rtp     (por defecto udp)
#   SCREENSTREAM_PORT   puerto                     (por defecto 8008)
#   SCREENSTREAM_TARGET IP de destino en udp       (por defecto: se anuncia)
#   SCREENSTREAM_NO_START  no arrancar el daemon al terminar
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
USER="${SCREENSTREAM_USER:-root}"
PASS="${SCREENSTREAM_PASS:-}"
MODE="${SCREENSTREAM_MODE:-udp}"
PORT="${SCREENSTREAM_PORT:-8008}"
TARGET="${SCREENSTREAM_TARGET:-}"
NO_START="${SCREENSTREAM_NO_START:-0}"

SSH_OPTS="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15 -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no"

say()  { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

[ -d "$HERE/console" ] || die "no encuentro console/ (ejecuta desde la raiz del repo)"

if [ -n "$PASS" ]; then
    _ASKPASS="$(mktemp /tmp/screenstream-askpass-XXXXXX.sh)"
    printf '#!/bin/sh\nprintf "%%s\\n" "%s"\n' "$PASS" > "$_ASKPASS"
    chmod 700 "$_ASKPASS"
    export SSH_ASKPASS="$_ASKPASS" SSH_ASKPASS_REQUIRE=force DISPLAY="${DISPLAY:-:0}"
fi
LOCALE_TMP=""
limpiar() { rm -f "${_ASKPASS:-}"; [ -n "$LOCALE_TMP" ] && rm -rf "$LOCALE_TMP"; return 0; }
trap limpiar EXIT

ssh_do()   { setsid ssh $SSH_OPTS "$USER@$HOST" "$@" </dev/null 2>&1 | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }
ssh_run()  { setsid ssh $SSH_OPTS "$USER@$HOST" 'sh -s' 2>&1 <<< "$1" | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true; }

say "comprobando la consola en $HOST ..."
ping -c1 -W3 "$HOST" >/dev/null 2>&1 || die "no responde el ping a $HOST"
ssh_do "echo ok" | grep -q ok || die "no puedo entrar por SSH en $USER@$HOST"

say "compilando los idiomas ..."
# .po -> .mo con la libreria estandar: no hace falta GNU gettext en el PC
LOCALE_TMP="$(mktemp -d /tmp/screenstream-locale-XXXXXX)"
python3 "$HERE/tools/po2mo.py" "$HERE/console/locale" "$LOCALE_TMP" \
    || die "hay un problema en las traducciones (console/locale/*.po)"

say "subiendo los ficheros ..."
# las carpetas primero: si no, en una consola nueva scp no tiene donde copiar
ssh_do "mkdir -p /userdata/screenstream /userdata/roms/ports" >/dev/null
for f in sscfg ssmetrics ssclients ssproto sswifi screencastd ui layout inputmap ipedit uiactions i18n menu; do
    setsid scp $SSH_OPTS "$HERE/console/$f.py" "$USER@$HOST:/userdata/screenstream/$f.py" </dev/null 2>&1 \
        | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
done
setsid scp $SSH_OPTS "$HERE/console/ScreenStream.sh" "$USER@$HOST:/userdata/roms/ports/ScreenStream.sh" </dev/null 2>&1 \
    | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
# los catalogos se sustituyen enteros: un idioma retirado no se queda alli
ssh_do "rm -rf /userdata/screenstream/locale" >/dev/null
setsid scp -r $SSH_OPTS "$LOCALE_TMP" "$USER@$HOST:/userdata/screenstream/locale" </dev/null 2>&1 \
    | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true

say "validando la sintaxis en la consola ..."
ssh_run '
mkdir -p /userdata/screenstream /userdata/roms/ports
chmod +x /userdata/screenstream/*.py /userdata/roms/ports/ScreenStream.sh
for f in /userdata/screenstream/*.py; do
    python3 -m py_compile "$f" || exit 1
done
sh -n /userdata/roms/ports/ScreenStream.sh || exit 1
# that every module arrived (scp failures are swallowed above): a missing
# one would only show up when the panel crashes on launch
cd /userdata/screenstream && python3 -c "import screencastd, sswifi, menu, layout, inputmap, uiactions, ipedit, i18n" || exit 1
for lang in es_419 pt_BR fr it de ru; do
    [ -f "/userdata/screenstream/locale/$lang/LC_MESSAGES/screenstream.mo" ] || { echo "NO_LOCALE $lang"; exit 1; }
done
python3 -c "import pygame" >/dev/null 2>&1 || { echo NO_PYGAME; exit 1; }
command -v ffmpeg >/dev/null || { echo NO_FFMPEG; exit 1; }
echo OK' | grep -q OK || die "la validacion en la consola fallo (falta pygame o ffmpeg, un fichero o un idioma, o hay un error de sintaxis)"

say "migrando la configuracion ..."
ssh_run "SCREENSTREAM_MODE='$MODE' SCREENSTREAM_PORT='$PORT' SCREENSTREAM_TARGET='$TARGET' python3 - <<'PY'
import os, sys
sys.path.insert(0, '/userdata/screenstream')
import sscfg
path = '/userdata/screenstream/config.json'
if os.path.exists(path):
    print('  config.json ya existe: se respeta (no se toca)')
else:
    cfg = dict(sscfg.DEFAULT_CONFIG)
    for key, field in (('modo','mode'), ('target','target'), ('puerto','port')):
        try:
            v = open('/userdata/screenstream/' + key).read().strip()
        except OSError:
            continue
        if v:
            cfg[field] = int(v) if field == 'port' else v
    for key, field, val in (('SCREENSTREAM_MODE','mode',os.environ.get('SCREENSTREAM_MODE','')),
                            ('SCREENSTREAM_PORT','port',os.environ.get('SCREENSTREAM_PORT','')),
                            ('SCREENSTREAM_TARGET','target',os.environ.get('SCREENSTREAM_TARGET',''))):
        if val:
            cfg[field] = int(val) if field == 'port' else val
    clean, errs = sscfg.validate(cfg)
    sscfg.save_config(path, clean)
    print('  config creada:', clean)
    for e in errs:
        print('  aviso:', e)
PY"

say "actualizando la entrada del menu Ports ..."
setsid scp $SSH_OPTS "$HERE/tools/gamelist_entry.py" "$USER@$HOST:/userdata/screenstream/gamelist_entry.py" </dev/null 2>&1 \
    | grep -vE "WARNING: connection|post-quantum|store now|openssh.com|Warning: Permanently added" || true
ssh_run 'python3 /userdata/screenstream/gamelist_entry.py /userdata/roms/ports/gamelist.xml' || true

say "retirando los ficheros de la v0.2.0 ..."
ssh_run '
for p in /proc/[0-9]*; do
    [ -r "$p/cmdline" ] || continue
    c=$(tr "\0" " " < "$p/cmdline" 2>/dev/null)
    case "$c" in
        *screenstream/stream.sh*|*screenstream/discover.py*|*screencastd.py*|*screenstream/ui.py*|*fbdev*)
            kill -KILL "${p#/proc/}" 2>/dev/null ;;
    esac
done
rm -f /userdata/screenstream/stream.sh /userdata/screenstream/discover.py
rm -f /var/run/screenstream.pid /var/run/screenstream.discover.pid /var/run/screenstream.sock
echo OK'

if [ "$NO_START" != "1" ]; then
    say "arrancando el daemon ..."
    ssh_run '
setsid nohup python3 /userdata/screenstream/screencastd.py >/tmp/screenstreamd.log 2>&1 &
i=0
while [ ! -S /var/run/screenstream.sock ] && [ "$i" -lt 20 ]; do sleep 0.5; i=$((i+1)); done
[ -S /var/run/screenstream.sock ] && echo "  daemon listo" || echo "  el daemon no arranco (mira /tmp/screenstreamd.log)"'
fi

IP="$(ssh_do "ip -4 addr show rename_wlan0 2>/dev/null || ip -4 addr show rename_wlan0 2>/dev/null" | tail -1)"
IP="$(ssh_do "ip -4 -o addr show scope global | awk '{print \$4}' | cut -d/ -f1 | head -1")"

printf '\n'
say "instalado. En la consola:  START > Ports > ScreenStream"
printf '\n'
# la URL real es la del daemon: un config.json existente puede estar en otro modo
URL_REAL="$(ssh_run '
python3 - <<PY 2>/dev/null
import json, socket
s = socket.socket(socket.AF_UNIX); s.settimeout(3); s.connect("/var/run/screenstream.sock")
s.sendall(b"{\"cmd\": \"url\"}\n")
print(json.loads(s.recv(4096).decode().splitlines()[0])["url"])
PY' | tail -1)"
case "$URL_REAL" in udp://*|http://*|tcp://*|smb://*) ;; *) URL_REAL="udp://@:$PORT" ;; esac
printf '  En la TV o el PC, abre:\n'
printf '    %s\n' "$URL_REAL"
printf '  Con la menor latencia, desde un PC con este repo:\n'
printf '    tools/watch.sh --host %s --mode <udp|http|tcp|rtp> --port <port>\n' "$IP"
case "$URL_REAL" in udp://*|smb://*)
    printf '  (en UDP/RTP el PC tiene que estar en la misma red y su firewall dejar entrar el puerto;\n'
    printf '   para anunciarte, desde ese PC:  echo x | nc -u -w1 %s 8007)\n' "$IP" ;;
esac
printf '\n'
printf '  La consola te muestra la URL exacta en pantalla y en:\n'
printf '    smb://%s/share/screenstream/url.txt\n' "$IP"
printf '\n'
