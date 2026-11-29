"""Tests of the pure part of bench v2 (tools/bench.py).

The session (SSH, console, receivers) is run by hand in front of the console;
what's tested here is what decides the numbers: which command each variant
measures (the daemon's own, via build_command), how each receiver is
launched and how the results are computed.
"""

import os
import subprocess
import sys

import pytest

import bench

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- variants -----------------------------------------------------------------


def test_una_variante_sin_claves_usa_los_valores_por_defecto():
    v = bench.parse_variant("base")
    assert v["name"] == "base"
    assert v["ts"] == "capture" and v["mode"] == "udp" and v["rx"] == "ffmpeg"
    assert v["ps"] is None and v["nice"] == 0 and v["load"] == 0
    assert v["fps"] == 30 and v["gop"] == 15 and v["preset"] == "ultrafast"


def test_una_variante_con_nombre_y_claves():
    v = bench.parse_variant("http-antiguo:mode=http,ts=frames,rx=lowlat,ps=off,nice=-5,load=3")
    assert v["name"] == "http-antiguo"
    assert (v["mode"], v["ts"], v["rx"], v["ps"], v["nice"], v["load"]) == \
        ("http", "frames", "lowlat", "off", -5, 3)


def test_una_variante_sin_nombre_se_llama_como_sus_claves():
    assert bench.parse_variant("fps=24,gop=6")["name"] == "fps=24,gop=6"


@pytest.mark.parametrize("mala", ["base:color=rojo", "x:mode=ftp", "x:load=9", "x:nice=muy",
                                  "x:ts=reloj", "x:rx=winamp", "x:ps=quizas", "x:fps"])
def test_una_variante_mal_escrita_se_rechaza(mala):
    with pytest.raises(ValueError):
        bench.parse_variant(mala)


def test_las_variantes_por_defecto_son_validas_y_cubren_los_ejes():
    variantes = [bench.parse_variant(t) for t in bench.DEFAULT_VARIANTS]
    ejes = {(v["ts"], v["mode"]) for v in variantes}
    assert {("frames", "udp"), ("capture", "udp"), ("frames", "http"),
            ("capture", "http"), ("frames", "tcp"), ("capture", "tcp")} <= ejes
    assert {v["rx"] for v in variantes} >= {"ffmpeg", "lowlat", "mpv", "paced"}
    # the 30 s bug only shows in a receiver that keeps time by the timestamps
    ejes_pautados = {(v["ts"], v["mode"]) for v in variantes if v["rx"] == "paced"}
    assert {("frames", "http"), ("capture", "http")} <= ejes_pautados
    assert {v["ps"] for v in variantes} >= {"on", "off"}
    assert {v["nice"] for v in variantes if v["load"]} >= {0, -5, -10}
    assert any(v["mode"] == "rtp" for v in variantes)
    assert len({v["name"] for v in variantes}) == len(variantes)


# --- what gets measured: the daemon's command --------------------------------------


def test_el_encoder_es_el_del_daemon():
    import screencastd
    v = bench.parse_variant("x:fps=24,gop=10")
    argv = bench.encoder_argv(v, "10.0.0.9", 8009, "/tmp/p.txt", "/tmp/s.sdp")
    cfg = dict(bench.sscfg.DEFAULT_CONFIG, mode="udp", target="10.0.0.9", port=8009,
               fps=24, gop=10, preset="ultrafast")
    assert argv == screencastd.build_command(cfg, "/tmp/p.txt", tuning={"timestamps": "capture"},
                                             sdp_path="/tmp/s.sdp")


def test_el_banco_compara_con_el_pipeline_antiguo():
    argv = bench.encoder_argv(bench.parse_variant("x:ts=frames"), "10.0.0.9", 8009)
    assert "setpts=N/30/TB" in argv[argv.index("-vf") + 1]


# --- receivers -----------------------------------------------------------------


def test_la_url_de_cada_modo():
    assert bench.receiver_url("udp", "10.0.0.2", 8009, "/tmp/s.sdp") == "udp://@:8009"
    assert bench.receiver_url("http", "10.0.0.2", 8009, "/tmp/s.sdp") == \
        "http://10.0.0.2:8009/stream.ts"
    assert bench.receiver_url("tcp", "10.0.0.2", 8009, "/tmp/s.sdp") == "tcp://10.0.0.2:8009"
    assert bench.receiver_url("rtp", "10.0.0.2", 8009, "/tmp/s.sdp") == "/tmp/s.sdp"


def _sigue(argv, flag, valor):
    return argv[argv.index(flag) + 1] == valor


def test_el_receptor_ffmpeg_entrega_video_crudo():
    argv = bench.receiver_argv("ffmpeg", "udp://@:8009", "udp", "/tmp/d")
    assert argv[0] == "ffmpeg" and argv[-1] == "pipe:1"
    assert _sigue(argv, "-pix_fmt", "rgb24") and _sigue(argv, "-i", "udp://@:8009")
    assert "nobuffer" not in argv          # like the old bench: comparable


def test_el_receptor_de_baja_latencia_es_el_de_ffplay():
    argv = bench.receiver_argv("lowlat", "udp://@:8009", "udp", "/tmp/d")
    for flag, valor in (("-fflags", "nobuffer"), ("-flags", "low_delay")):
        assert _sigue(argv, flag, valor)
    assert argv.index("-fflags") < argv.index("-i")


def test_el_receptor_de_baja_latencia_sondea_lo_justo_para_saber_el_tamano():
    # joining a stream that's already running, with -probesize 32 ffmpeg doesn't see an SPS and
    # starts with no size ("unspecified size", measured): the raw video comes out garbage.
    # Probing more only delays the start, not the latency (nobuffer/low_delay).
    argv = bench.receiver_argv("lowlat", "udp://@:8009", "udp", "/tmp/d")
    assert int(argv[argv.index("-probesize") + 1]) >= 200000
    assert int(argv[argv.index("-analyzeduration") + 1]) >= 200000


def test_rtp_permite_sus_protocolos():
    argv = bench.receiver_argv("lowlat", "/tmp/s.sdp", "rtp", "/tmp/d")
    assert _sigue(argv, "-protocol_whitelist", "file,udp,rtp")


def test_vlc_se_mide_con_su_filtro_de_capturas():
    argv = bench.receiver_argv("vlc", "udp://@:8009", "udp", "/tmp/d")
    assert "--video-filter=scene" in argv and "--scene-path=/tmp/d" in argv
    assert "--network-caching=100" in argv and "--avcodec-hw=none" in argv
    assert argv[-1] == "udp://@:8009"


def test_mpv_se_mide_volcando_cada_frame():
    argv = bench.receiver_argv("mpv", "/tmp/s.sdp", "rtp", "/tmp/d")
    assert argv[0] == "mpv"
    assert "--profile=low-latency" in argv and "--untimed" in argv
    assert "--vo=image" in argv and "--vo-image-outdir=/tmp/d" in argv
    assert "--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]" in argv


# --- computations ----------------------------------------------------------------------


def test_resumen():
    assert bench.summarize([0.3, 0.1, 0.2]) == {"n": 3, "median": 0.2, "min": 0.1, "max": 0.3}
    assert bench.summarize([]) == {"n": 0, "median": None, "min": None, "max": None}


def test_latencia_con_el_desfase_de_reloj():
    # offset = console clock - PC clock
    assert bench.latency(100.0, 100.25, 0.05) == pytest.approx(0.30)


def test_el_desfase_sale_de_la_sonda_mas_rapida():
    sondas = [(10.0, 20.5, 10.4), (11.0, 21.02, 11.04)]
    assert bench.best_offset(sondas) == pytest.approx(10.0)


def test_cpu_del_encoder():
    assert bench.cpu_percent(1000, 1270, 2.0) == pytest.approx(135.0)


def test_es_rojo_con_la_tolerancia_del_detector():
    assert bench.is_red((253, 0, 0))
    assert not bench.is_red((120, 0, 0))
    assert not bench.is_red((0, 0, 0))


# --- dry-run: it doesn't touch the console -------------------------------------------------


def test_dry_run_lista_las_variantes_y_su_comando():
    r = subprocess.run([sys.executable, os.path.join(RAIZ, "tools", "bench.py"), "--dry-run",
                        "--variants", "a:mode=http;b:ts=frames"],
                       capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert "a" in r.stdout and "b" in r.stdout
    assert "http://0.0.0.0:" in r.stdout and "setpts=N/30/TB" in r.stdout


def test_vlc_en_flatpak_escribe_en_su_propia_carpeta(tmp_path):
    # the VLC flatpak has its own private /tmp: what it writes there doesn't show up on
    # the PC and its scene filter fails ("could not create snapshot")
    d = bench.receiver_dir("vlc", str(tmp_path / "trabajo"), vlc_flatpak=True, home=str(tmp_path))
    assert d.startswith(str(tmp_path / ".var" / "app" / "org.videolan.VLC"))
    assert os.path.isdir(d)


def test_los_demas_receptores_escriben_en_el_trabajo(tmp_path):
    trabajo = tmp_path / "trabajo"
    trabajo.mkdir()
    for rx in ("ffmpeg", "lowlat", "mpv"):
        assert bench.receiver_dir(rx, str(trabajo), vlc_flatpak=True).startswith(str(trabajo))
    assert bench.receiver_dir("vlc", str(trabajo), vlc_flatpak=False).startswith(str(trabajo))


def test_el_receptor_pautado_lee_al_ritmo_de_las_marcas_de_tiempo():
    # like a player (VLC): it consumes at the timestamps' pace, so it inherits
    # the delay if the timeline runs ahead. mpv --vo=image does NOT do it even without
    # --untimed (measured: 3 s of video in 0.21 s); ffmpeg -readrate 1 does (2.5 s).
    argv = bench.receiver_argv("paced", "http://10.0.0.2:8009/stream.ts", "http", "/tmp/d")
    assert argv[0] == "ffmpeg"
    assert _sigue(argv, "-readrate", "1") and argv.index("-readrate") < argv.index("-i")
    assert argv[-1] == "pipe:1"


def test_mpvsync_ya_no_existe():
    with pytest.raises(ValueError):
        bench.parse_variant("x:rx=mpvsync")


def test_el_desfase_por_udp_elige_la_sonda_mas_rapida():
    # a full ssh per probe (handshake, password, python) skewed the midpoint by ~0.2 s;
    # over UDP a probe costs a single network round trip
    sondas = [(1.000, 11.010, 1.040), (2.000, 12.002, 2.004), (3.000, 13.050, 3.090)]
    assert bench.best_offset(sondas) == pytest.approx(10.0)
    assert bench.probe_rtt(sondas) == pytest.approx(0.004)


def test_la_cpu_sin_proceso_vivo_no_se_inventa():
    # in http/tcp the encoder can be gone: 0 ticks gave negative CPU
    assert bench.cpu_percent(1000, 0, 2.0) is None
    assert bench.cpu_percent(0, 0, 2.0) is None
