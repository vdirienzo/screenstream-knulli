"""Tests of tools/watch.sh: the command to watch the stream on the PC.

Each player with its low-latency flags (the usual ones for each, and the
ones the bench measures). With --print it doesn't launch anything: it prints the command.
"""

import os
import subprocess

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WATCH = os.path.join(RAIZ, "tools", "watch.sh")


def _print(*args):
    r = subprocess.run(["bash", WATCH, "--print", "--host", "10.0.0.2", "--port", "8009"]
                       + list(args), capture_output=True, text=True, timeout=10)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_vlc_con_cache_corta():
    linea = _print("--player", "vlc", "--mode", "udp")
    assert "--network-caching=100" in linea
    assert linea.endswith("udp://@:8009")


def test_mpv_con_el_perfil_de_baja_latencia():
    linea = _print("--player", "mpv", "--mode", "udp")
    assert "--profile=low-latency" in linea and "--untimed" in linea
    assert linea.startswith("mpv ")


def test_ffplay_sin_bufer():
    linea = _print("--player", "ffplay", "--mode", "http")
    for flag in ("-fflags nobuffer", "-flags low_delay", "-framedrop", "-sync ext"):
        assert flag in linea
    assert linea.endswith("http://10.0.0.2:8009/stream.ts")


def test_tcp():
    assert _print("--player", "ffplay", "--mode", "tcp").endswith("tcp://10.0.0.2:8009")


def test_rtp_abre_un_sdp_y_permite_sus_protocolos():
    linea = _print("--player", "ffplay", "--mode", "rtp")
    assert "-protocol_whitelist file,udp,rtp" in linea
    assert linea.endswith(".sdp")
    mpv = _print("--player", "mpv", "--mode", "rtp")
    # quoted: in zsh the [] unquoted is a glob ("no matches found")
    assert "'--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]'" in mpv


def test_print_en_rtp_deja_el_sdp_que_nombra():
    linea = _print("--player", "ffplay", "--mode", "rtp")
    sdp = linea.split()[-1]
    assert os.path.exists(sdp)
    assert "m=video 8009 RTP/AVP 96" in open(sdp).read()


def test_el_sdp_describe_h264_por_rtp():
    sdp = _print("--mode", "rtp", "--print-sdp")
    assert "m=video 8009 RTP/AVP 96" in sdp
    assert "a=rtpmap:96 H264/90000" in sdp
    assert "a=fmtp:96 packetization-mode=1" in sdp
    # c= is where the media is sent: the receiver itself. With the console's IP, ffmpeg/mpv
    # tried to listen on an IP that isn't the PC's ("bind failed: Cannot assign
    # requested address", measured): 0.0.0.0 = listen on any.
    assert "c=IN IP4 0.0.0.0" in sdp
    assert "o=- 0 0 IN IP4 10.0.0.2" in sdp


def test_rechaza_un_reproductor_desconocido():
    r = subprocess.run(["bash", WATCH, "--print", "--player", "winamp"],
                       capture_output=True, text=True, timeout=10)
    assert r.returncode != 0
