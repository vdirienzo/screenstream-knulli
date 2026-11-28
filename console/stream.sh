#!/bin/sh
# ScreenStream para KNULLI - RG40XX-H / RG35XX H-SP / RG40XX V (Allwinner H700)
#
# Captura el framebuffer de la consola (/dev/fb0), lo codifica a H.264 y lo
# envia por la red a un TV, monitor o PC.
#
#   stream.sh udp  [puerto]   MPEG-TS por UDP a una IP concreta (menor latencia)
#   stream.sh http [puerto]   MPEG-TS por HTTP  (el cliente inicia: vale entre redes)
#   stream.sh tcp  [puerto]   H.264 crudo por TCP (el cliente inicia)
#
# En la consola vive en:  /userdata/screenstream/stream.sh
# Configuracion:
#   /userdata/screenstream/modo    -> udp | http | tcp        (por defecto udp)
#   /userdata/screenstream/target  -> IP de destino para udp   (por defecto multicast)
#   /userdata/screenstream/puerto  -> puerto                   (por defecto 8008)
#
# Un solo cliente a la vez. Al desconectarse vuelve a escuchar solo.
set -u

MODO="${1:-udp}"
PUERTO="${2:-8008}"
FPS="${SCREENSTREAM_FPS:-30}"
PIDF=/var/run/screenstream.pid
CONF=/userdata/screenstream/target

FFMPEG="$(command -v ffmpeg 2>/dev/null)"
[ -n "$FFMPEG" ] || { echo "screenstream: ffmpeg no encontrado" >&2; exit 1; }

# Si el puerto ya esta ocupado no hay nada que hacer: evita un segundo
# codificador que muere en silencio al no poder hacer bind.
if ss -lnt 2>/dev/null | grep -q ":${PUERTO}[[:space:]]"; then
    echo "screenstream: el puerto ${PUERTO} ya esta ocupado" >&2
    exit 1
fi

# -tune zerolatency + sin B-frames: el encoder no acumula frames.
# -g 12: un keyframe cada 0,4 s, para que el receptor se recupere rapido
#         de un paquete perdido (UDP) sin esperar mucho.
VF="settb=AVTB,setpts=N/${FPS}/TB,realtime,fps=${FPS},format=yuv420p"
ENC="-c:v libx264 -preset ultrafast -tune zerolatency -bf 0 -g 12 -r ${FPS} -profile:v baseline -pix_fmt yuv420p"

case "$MODO" in
  udp)
    while true; do
      # El destino se relee en cada iteracion: si discover.py lo cambia
      # (cliente nuevo anunciado), el reinicio del encoder lo aplica.
      TARGET="$(tr -d '[:space:]' < "$CONF" 2>/dev/null)"
      [ -n "$TARGET" ] || TARGET="239.255.42.99"
      echo "screenstream: udp -> ${TARGET}:${PUERTO}" >&2
      "$FFMPEG" -hide_banner -loglevel warning \
        -f fbdev -framerate "$FPS" -i /dev/fb0 -vf "$VF" $ENC \
        -flush_packets 1 -muxdelay 0 -muxpreload 0 \
        -f mpegts "udp://${TARGET}:${PUERTO}?pkt_size=1316&flush_packets=1"
      sleep 1
    done
    ;;

  http)
    while true; do
      "$FFMPEG" -hide_banner -loglevel warning \
        -f fbdev -framerate "$FPS" -i /dev/fb0 -vf "$VF" $ENC \
        -flush_packets 1 -muxdelay 0 -muxpreload 0 \
        -listen 1 -f mpegts "http://0.0.0.0:${PUERTO}/stream.ts"
      sleep 1
    done
    ;;

  tcp)
    while true; do
      "$FFMPEG" -hide_banner -loglevel warning \
        -f fbdev -framerate "$FPS" -i /dev/fb0 -vf "$VF" $ENC -f h264 - 2>/dev/null |
      "$FFMPEG" -hide_banner -loglevel warning \
        -re -fflags nobuffer -f h264 -i - -c:v copy \
        -f h264 "tcp://0.0.0.0:${PUERTO}?listen=1"
      sleep 1
    done
    ;;

  *)
    echo "screenstream: modo '$MODO' no valido (udp|http|tcp)" >&2
    exit 1
    ;;
esac
