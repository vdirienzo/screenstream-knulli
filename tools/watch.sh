#!/bin/bash
# ScreenStream - watch the console's stream on the PC with low latency.
#
#   tools/watch.sh                                  # mpv (or ffplay/vlc), udp, port 8008
#   tools/watch.sh --player ffplay --mode rtp --host 192.168.100.212 --port 8010
#   tools/watch.sh --player vlc --mode http --print # only prints the command
#
# Each player with its low-latency flags:
#   mpv    --profile=low-latency --untimed: no demuxer or cache buffer,
#          minimal probing, and it presents each frame as soon as it's decoded.
#   ffplay -fflags nobuffer -flags low_delay -framedrop -sync ext: the same
#          in ffmpeg, dropping late frames and following the stream's clock.
#   vlc    --network-caching=100: VLC always keeps a buffer; 100 ms is the minimum
#          that doesn't stutter on a 5 GHz Wi-Fi.
# In RTP the players need an SDP (codec and port): it's generated here.
# --print-sdp prints it (the bench uses it).
set -euo pipefail

PLAYER=""
MODE="udp"
HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
PORT="${SCREENSTREAM_PORT:-8008}"
PRINT=0
PRINT_SDP=0

die() { printf 'watch.sh: %s\n' "$*" >&2; exit 2; }

while [ $# -gt 0 ]; do
    case "$1" in
        --player) PLAYER="${2:?missing --player}"; shift 2 ;;
        --mode)   MODE="${2:?missing --mode}"; shift 2 ;;
        --host)   HOST="${2:?missing --host}"; shift 2 ;;
        --port)   PORT="${2:?missing --port}"; shift 2 ;;
        --print)  PRINT=1; shift ;;
        --print-sdp) PRINT_SDP=1; shift ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

case "$MODE" in udp|http|tcp|rtp) ;; *) die "invalid mode: $MODE (udp|http|tcp|rtp)" ;; esac

sdp() {
    # c= is where the media arrives (this PC): 0.0.0.0 = listen on any interface.
    # With the console's IP ffmpeg/mpv fail with "bind failed: Cannot assign requested address".
    printf 'v=0\no=- 0 0 IN IP4 %s\ns=ScreenStream\nc=IN IP4 0.0.0.0\nt=0 0\n' "$HOST"
    printf 'm=video %s RTP/AVP 96\na=rtpmap:96 H264/90000\na=fmtp:96 packetization-mode=1\n' "$PORT"
}

if [ "$PRINT_SDP" -eq 1 ]; then
    sdp
    exit 0
fi

case "$MODE" in
    udp)  URL="udp://@:$PORT" ;;
    http) URL="http://$HOST:$PORT/stream.ts" ;;
    tcp)  URL="tcp://$HOST:$PORT" ;;
    rtp)  URL="${TMPDIR:-/tmp}/screenstream-$PORT.sdp"
          # also with --print: the printed command has to work as is
          sdp > "$URL" ;;
esac

if [ -z "$PLAYER" ]; then
    for p in mpv ffplay vlc; do
        if command -v "$p" >/dev/null 2>&1; then PLAYER="$p"; break; fi
    done
    [ -n "$PLAYER" ] || PLAYER=vlc
fi

VLC="vlc"
if ! command -v vlc >/dev/null 2>&1 && command -v flatpak >/dev/null 2>&1 \
        && flatpak info org.videolan.VLC >/dev/null 2>&1; then
    VLC="flatpak run org.videolan.VLC"
fi

case "$PLAYER" in
    mpv)
        CMD=(mpv --profile=low-latency --untimed)
        [ "$MODE" = rtp ] && CMD+=("--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]")
        ;;
    ffplay)
        CMD=(ffplay -hide_banner -fflags nobuffer -flags low_delay -framedrop -sync ext
             -probesize 32 -analyzeduration 0)
        [ "$MODE" = rtp ] && CMD+=(-protocol_whitelist file,udp,rtp)
        ;;
    vlc)
        # shellcheck disable=SC2206
        CMD=($VLC --network-caching=100)
        ;;
    *) die "unknown player: $PLAYER (mpv|ffplay|vlc)" ;;
esac
CMD+=("$URL")

if [ "$PRINT" -eq 1 ]; then
    # copy-and-paste: the arguments with shell characters ([] in zsh) go quoted
    salida=""
    for arg in "${CMD[@]}"; do
        case "$arg" in
            *[!A-Za-z0-9_./:@=+,%-]*) salida+="'${arg//\'/\'\\\'\'}' " ;;
            *) salida+="$arg " ;;
        esac
    done
    printf '%s\n' "${salida% }"
else
    exec "${CMD[@]}"
fi
