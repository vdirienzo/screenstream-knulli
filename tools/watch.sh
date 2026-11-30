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
#   vlc    short buffer, clock without jitter and a single decoding thread
#          (see the measurements below, in the vlc case).
# In RTP the players need an SDP (codec and port): it's generated here.
# --print-sdp prints it (the bench uses it).
# --audio: the console sends the game's sound too (Settings -> Audio): mpv goes
# with --video-sync=desync (the picture does not wait for the audio clock:
# that is where the delay with sound comes from) and the SDP
# describes the Opus session, two ports up.
set -euo pipefail

PLAYER=""
MODE="udp"
HOST="${SCREENSTREAM_HOST:-192.168.100.212}"
PORT="${SCREENSTREAM_PORT:-8008}"
PRINT=0
PRINT_SDP=0
AUDIO=0

die() { printf 'watch.sh: %s\n' "$*" >&2; exit 2; }

while [ $# -gt 0 ]; do
    case "$1" in
        --player) PLAYER="${2:?missing --player}"; shift 2 ;;
        --mode)   MODE="${2:?missing --mode}"; shift 2 ;;
        --host)   HOST="${2:?missing --host}"; shift 2 ;;
        --port)   PORT="${2:?missing --port}"; shift 2 ;;
        --print)  PRINT=1; shift ;;
        --print-sdp) PRINT_SDP=1; shift ;;
        --audio)  AUDIO=1; shift ;;
        -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
        *) die "unknown option: $1" ;;
    esac
done

case "$MODE" in udp|http|tcp|rtp) ;; *) die "invalid mode: $MODE (udp|http|tcp|rtp)" ;; esac

sdp() {
    # c= is where the media arrives (this PC): 0.0.0.0 = listen on any interface.
    # With the console's IP ffmpeg/mpv fail with "bind failed: Cannot assign requested address".
    printf 'v=0\no=- 0 0 IN IP4 %s\ns=ScreenStream\nc=IN IP4 0.0.0.0\nt=0 0\n' "$HOST"
    printf 'm=video %s RTP/AVP 96\na=rtpmap:96 H264/90000\na=fmtp:96 packetization-mode=1\n' "$PORT"
    if [ "$AUDIO" -eq 1 ]; then
        printf 'm=audio %s RTP/AVP 97\na=rtpmap:97 opus/48000/2\na=fmtp:97 sprop-stereo=1\n' \
            "$((PORT + 2))"
    fi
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
        CMD=(mpv --profile=low-latency)
        # with sound the picture is not synced to the audio clock: mpv holds
        # the video until the audio catches up, and that is where the delay
        # with sound comes from (measured on the PC, 2026-11-29: 1,36 s with
        # the default --video-sync=audio and 0,21 s with --video-sync=desync)
        if [ "$AUDIO" -eq 1 ]; then CMD+=(--video-sync=desync); else CMD+=(--untimed); fi
        [ "$MODE" = rtp ] && CMD+=("--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]")
        ;;
    ffplay)
        CMD=(ffplay -hide_banner -fflags nobuffer -flags low_delay -framedrop -sync ext
             -probesize 32 -analyzeduration 0)
        [ "$MODE" = rtp ] && CMD+=(-protocol_whitelist file,udp,rtp)
        ;;
    vlc)
        # Measured with a real game running (tools/glass.py --juego, Aliens):
        #   --clock-jitter=0      VLC re-anchors its clock instead of enlarging the buffer
        #                         every time the clock arrives late (the buffer only grows)
        #   --avcodec-threads=1   without it it decodes with 6 threads on frames, which hold frames back
        #   UDP/RTP: 60 ms + no dropping or hurrying late frames: 0.222 s, 0 lost
        #   HTTP: 100 ms (60 gave spikes of 0.43 s): 0.201 s, 30 fps
        # shellcheck disable=SC2206
        if [ "$MODE" = http ] || [ "$MODE" = tcp ]; then
            CMD=($VLC --network-caching=100 --clock-jitter=0 --avcodec-threads=1)
        else
            CMD=($VLC --network-caching=60 --clock-jitter=0 --avcodec-threads=1
                 --no-drop-late-frames --no-avcodec-hurry-up)
        fi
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
