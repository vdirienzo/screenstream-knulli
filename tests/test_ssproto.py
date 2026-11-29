"""Tests del protocolo del socket de control y del comando de ffmpeg."""

import os

import pytest

import screencastd
import ssproto


def test_parse_request_valido():
    assert ssproto.parse_request('{"cmd":"status"}\n') == {"cmd": "status"}


def test_parse_request_invalido():
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request("no json")
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request('{"no":"cmd"}\n')


def test_parse_request_acepta_espacios():
    assert ssproto.parse_request('  {"cmd":"status"}  \n') == {"cmd": "status"}


def test_parse_request_vacia():
    with pytest.raises(ssproto.ProtocolError):
        ssproto.parse_request("\n")


def test_format_response_termina_en_salto():
    assert ssproto.format_response({"ok": True}) == '{"ok": true}\n'


def test_format_response_escapa_las_saltos():
    out = ssproto.format_response({"error": "linea\nlinea"})
    assert "\n" not in out[:-1]
    assert out.endswith("\n")


def _cfg(**kw):
    base = {"mode": "udp", "target": "10.0.0.5", "port": 8008, "fps": 30,
            "gop": 15, "preset": "ultrafast"}
    base.update(kw)
    return base


def test_build_command_udp():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert cmd[:2] == ["ffmpeg", "-hide_banner"]
    assert "udp://10.0.0.5:8008?pkt_size=1316&flush_packets=1" in cmd
    assert "-g" in cmd and cmd[cmd.index("-g") + 1] == "15"
    assert "/tmp/p.txt" in cmd


def test_build_command_http():
    cmd = screencastd.build_command(_cfg(mode="http"), "/tmp/p.txt")
    assert "http://0.0.0.0:8008/stream.ts" in cmd
    assert "-listen" in cmd


def test_build_command_tcp():
    cmd = screencastd.build_command(_cfg(mode="tcp"), "/tmp/p.txt")
    assert "tcp://0.0.0.0:8008?listen=1" in cmd


def test_build_command_repite_las_cabeceras():
    # sin repeat-headers un cliente UDP que entra tarde no decodifica
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert "-x264opts" in cmd
    assert cmd[cmd.index("-x264opts") + 1] == "repeat-headers"


def test_el_audio_entra_con_isync_cero():
    # sin -isync 0 el muxador retiene la imagen esperando al sonido: medido
    # en la consola, el video se queda 366 ms detrás del audio en el fichero
    # (con -isync 0 quedan a 25 ms)
    cmd = screencastd.build_command(_cfg(audio=True), "/tmp/p.txt")
    assert "-isync" in cmd
    assert cmd[cmd.index("-isync") + 1] == "0"


def test_el_audio_no_sale_en_tcp():
    # TCP lleva H.264 crudo: no hay donde poner el sonido
    cmd = screencastd.build_command(_cfg(mode="tcp", audio=True), "/tmp/p.txt")
    assert "@DEFAULT_MONITOR@" not in cmd
    assert "-c:a" not in cmd


def test_el_muxador_espera_poco_al_sonido():
    # -max_interleave_delta: quanto tiempo puede el muxador retener un
    # fotograma esperando el audio. Con 100 ms la imagen esperaba de más.
    cmd = screencastd.build_command(_cfg(audio=True), "/tmp/p.txt")
    assert "-max_interleave_delta" in cmd
    espera = int(cmd[cmd.index("-max_interleave_delta") + 1])
    assert espera <= 40000, "el muxador retiene la imagen hasta %d ms" % (espera,)


def test_build_command_no_usa_el_filtro_realtime():
    # medido: quitarlo ahorra ~130 ms de latencia
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    filtro = cmd[cmd.index("-vf") + 1]
    assert "realtime" not in filtro
    assert cmd[cmd.index("-r") + 1] == "30"


def test_build_command_es_una_lista_de_argumentos():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert isinstance(cmd, list)
    assert all(isinstance(a, str) for a in cmd)


def test_el_lock_se_adquiere_si_el_fichero_no_existe(tmp_path):
    lock = tmp_path / "daemon.pid"
    assert screencastd.acquire_lock(str(lock)) is True
    assert lock.read_text().strip() == str(os.getpid())


def test_el_lock_se_rechaza_si_otro_proceso_lo_tiene(tmp_path):
    lock = tmp_path / "daemon.pid"
    # el PID 1 (init) siempre esta vivo
    lock.write_text("1")
    assert screencastd.acquire_lock(str(lock)) is False


def test_el_lock_se_adquiere_si_el_pid_guarded_ya_no_existe(tmp_path):
    lock = tmp_path / "daemon.pid"
    lock.write_text("999999")
    assert screencastd.acquire_lock(str(lock)) is True


def test_el_lock_se_rechaza_por_segunda_vez(tmp_path):
    lock = tmp_path / "daemon.pid"
    assert screencastd.acquire_lock(str(lock)) is True
    assert screencastd.acquire_lock(str(lock)) is False



# --- timestamps from the capture clock -----------------------------------------
# With setpts=N/fps each frame was stamped 1/fps after the previous one, however
# long it actually took. In HTTP/TCP ffmpeg probes the framebuffer, waits for
# the player and then catches up faster than real time: measured, 15.9 s of video
# in 9.5 s after waiting 8 s. The player inherited the wait as delay.


def _antes_de_la_entrada(cmd, opcion):
    i = cmd.index(opcion)
    return i < cmd.index("-i")


def test_las_marcas_de_tiempo_son_las_de_captura():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert cmd[cmd.index("-fflags") + 1] == "+nobuffer"
    assert cmd[cmd.index("-use_wallclock_as_timestamps") + 1] == "1"
    assert _antes_de_la_entrada(cmd, "-fflags")
    assert _antes_de_la_entrada(cmd, "-use_wallclock_as_timestamps")
    assert cmd[cmd.index("-vf") + 1] == "format=yuv420p"


@pytest.mark.parametrize("mode", ["udp", "http", "tcp", "rtp"])
def test_refresco_intra_en_vez_de_keyframes(mode):
    # periodic intra refresh: a column of intra blocks sweeps the picture every gop
    # frames, instead of a keyframe (5-10x the size of a frame) every gop frames. Each
    # frame weighs about the same: no burst that the Wi-Fi and the player have to
    # absorb. Measured with Aliens, alternating: the same latency in VLC and no lost
    # frames in any round.
    cmd = screencastd.build_command(_cfg(mode=mode, gop=15), "/tmp/p.txt", sdp_path="/tmp/s.sdp")
    assert cmd[cmd.index("-intra-refresh") + 1] == "1"
    assert cmd[cmd.index("-g") + 1] == "15"


def test_vbv_de_un_frame_y_medio():
    # VBV: no frame can be much bigger than the average (bufsize ~1.5 frames at 6 Mbit/s,
    # 30 fps). Without it a scene change goes out as one burst and arrives late.
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert cmd[cmd.index("-maxrate") + 1] == "6M"
    assert cmd[cmd.index("-bufsize") + 1] == "300k"


def test_sin_filtro_fps_que_retiene_un_frame():
    # the fps filter only lets a frame out when the next one arrives (to decide whether
    # to drop it): one frame of delay. -r keeps the constant rate without holding it back.
    # Measured with Aliens running, alternating 3 rounds: VLC 0.241 -> 0.204 s.
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert "fps=" not in cmd[cmd.index("-vf") + 1]
    assert cmd[cmd.index("-r") + 1] == "30"


def test_mpegts_marca_la_discontinuidad_inicial():
    # each change of setting restarts the encoder and the timestamps start over
    # from zero: marked, the player resynchronizes instead of dropping frames
    for mode in ("udp", "http"):
        cmd = screencastd.build_command(_cfg(mode=mode), "/tmp/p.txt")
        assert cmd[cmd.index("-mpegts_flags") + 1] == "+initial_discontinuity", mode
    tcp = screencastd.build_command(_cfg(mode="tcp"), "/tmp/p.txt")
    assert "-mpegts_flags" not in tcp


def test_el_banco_puede_pedir_el_pipeline_antiguo():
    cmd = screencastd.build_command(_cfg(), "/tmp/p.txt", tuning={"timestamps": "frames"})
    assert cmd[cmd.index("-vf") + 1] == "settb=AVTB,setpts=N/30/TB,fps=30,format=yuv420p"
    assert "-use_wallclock_as_timestamps" not in cmd
    assert "-fflags" not in cmd


# --- RTP + SDP mode --------------------------------------------------------------


def test_build_command_rtp():
    cmd = screencastd.build_command(_cfg(mode="rtp"), "/tmp/p.txt", sdp_path="/tmp/s.sdp")
    assert cmd[cmd.index("-f", cmd.index("-progress")) + 1] == "rtp"
    assert cmd[cmd.index("-sdp_file") + 1] == "/tmp/s.sdp"
    assert cmd[-1] == "rtp://10.0.0.5:8008?pkt_size=1200"
    assert "-mpegts_flags" not in cmd


# --- the MPEG-TS clock has to go ahead of the frames ---------------------------------
# With -muxdelay 0 the PCR goes out at the same instant as each frame's DTS: the decoder
# has no margin (it violates T-STD) and VLC, which syncs to the PCR, takes everything as
# late. Measured (tools/glass.py, VLC --network-caching=100, UDP): with 0 and 0.1 VLC
# freezes the picture (latency growing 1 s per second); with 0.2, stable at 0.37 s.
# mpv/ffplay in low latency don't change (0.17-0.18 s).


def test_udp_adelanta_el_reloj_200_ms():
    cmd = screencastd.build_command(_cfg(mode="udp"), "/tmp/p.txt")
    assert cmd[cmd.index("-muxdelay") + 1] == "0.2"


def test_http_no_lo_necesita():
    # measured: over HTTP VLC --network-caching=100 is stable with 0 (0.324 s) and
    # 0.2 only adds delay (0.546 s)
    cmd = screencastd.build_command(_cfg(mode="http"), "/tmp/p.txt")
    assert cmd[cmd.index("-muxdelay") + 1] == "0"


def test_sin_mpegts_no_hay_retraso_de_mux():
    for mode in ("tcp", "rtp"):
        cmd = screencastd.build_command(_cfg(mode=mode), "/tmp/p.txt", sdp_path="/tmp/s.sdp")
        assert cmd[cmd.index("-muxdelay") + 1] == "0", mode


# --- audio -------------------------------------------------------------------
# The game's sound comes from the monitor of PipeWire's default output (what the
# console's speaker or HDMI is playing), in Opus: the codec with the least delay.


def test_sin_audio_el_comando_no_cambia():
    sin = screencastd.build_command(_cfg(), "/tmp/p.txt")
    assert sin == screencastd.build_command(_cfg(audio=False), "/tmp/p.txt")
    assert "pulse" not in sin and "-c:a" not in sin


@pytest.mark.parametrize("mode", ["udp", "http"])
def test_con_audio_captura_el_monitor_y_lo_codifica_en_opus(mode):
    cmd = screencastd.build_command(_cfg(mode=mode, audio=True), "/tmp/p.txt")
    i = cmd.index("pulse")
    assert cmd[i - 1] == "-f" and cmd[cmd.index("-i", i) + 1] == "@DEFAULT_MONITOR@"
    # 20 ms fragments: by default PipeWire hands the recording over in big blocks
    # and the muxer would hold the picture back waiting for the sound
    assert cmd[cmd.index("-fragment_size") + 1] == "3840"
    assert cmd[cmd.index("-c:a") + 1] == "libopus"
    assert cmd[cmd.index("-application") + 1] == "lowdelay"
    assert ["-map", "0:v", "-map", "1:a"] == cmd[cmd.index("-map"):cmd.index("-map") + 4]
    # the muxer never holds a frame more than MAX_INTERLEAVE_DELTA waiting
    # for the sound: it was 100 ms and the picture waited that long
    assert cmd[cmd.index("-max_interleave_delta") + 1] == str(screencastd.MAX_INTERLEAVE_DELTA)
    # each Opus packet in its own PES, as soon as it's encoded: by default the TS
    # muxer gathers ~2.9 KB of audio (measured on the PC: the sound arrived 88 ms
    # later than the picture of the same instant, and VLC took it as late)
    assert cmd[cmd.index("-pes_payload_size") + 1] == "0"
    # constant 240-byte packets: in silence VBR Opus makes packets of a few bytes and
    # the muxer gathers them again (up to 100 ms)
    assert cmd[cmd.index("-vbr") + 1] == "off"
    # the screen is still input 0, with the capture clock
    assert cmd.index("fbdev") < i


@pytest.mark.parametrize("mode", ["udp", "http", "rtp"])
def test_el_sonido_se_alinea_con_la_pantalla(mode):
    # ffmpeg puts each input at zero on its own, and PipeWire starts a moment after
    # the screen: the sound came out "behind" by that difference and ffmpeg 7 held the
    # picture back to keep them together (measured with Aliens: 0.85 s and 1.7 fps; on
    # a static screen ~100 duplicated frames in 8 s). Both are wall-clock times: -isync 0
    # aligns the sound with the screen (0 duplicated).
    cmd = screencastd.build_command(_cfg(mode=mode, audio=True), "/tmp/p.txt", sdp_path="/tmp/s.sdp")
    i = cmd.index("pulse")
    assert cmd[i - 3:i - 1] == ["-isync", "0"]
    # and stamped with the instant it's read, like the screen: the pulse input
    # subtracts the latency PipeWire reports for the monitor (~0.4 s, which is what's
    # left until the speaker plays it, not how old the sound is) and the picture
    # waited for it (measured: 0.46 s instead of 0.07 s)
    entrada = cmd[i:cmd.index("-i", i)]
    assert entrada[entrada.index("-use_wallclock_as_timestamps") + 1] == "1"


def test_con_audio_el_rtp_va_por_otro_puerto_en_el_mismo_sdp():
    cmd = screencastd.build_command(_cfg(mode="rtp", audio=True), "/tmp/p.txt",
                                    sdp_path="/tmp/s.sdp")
    salidas = [x for x in cmd if x.startswith("rtp://")]
    assert salidas == ["rtp://10.0.0.5:8008?pkt_size=1200", "rtp://10.0.0.5:8010?pkt_size=1200"]
    # RTP carries one stream per session: the video, then the audio with its encoder
    video, audio = cmd.index(salidas[0]), cmd.index(salidas[1])
    assert cmd.index("libx264") < video < cmd.index("libopus") < audio
    # and each session has only its stream (the RTP muxer refuses two)
    assert [cmd[i + 1] for i, x in enumerate(cmd[:video]) if x == "-map"] == ["0:v"]
    assert [cmd[i + 1] for i, x in enumerate(cmd) if x == "-map" and i > video] == ["1:a"]
    assert cmd.count("-sdp_file") == 1


def test_en_tcp_no_hay_audio():
    # TCP sends raw H.264: there's nowhere to put the sound
    cmd = screencastd.build_command(_cfg(mode="tcp", audio=True), "/tmp/p.txt")
    assert "pulse" not in cmd and "-c:a" not in cmd


def test_el_audio_reinicia_el_stream_y_se_informa():
    assert "audio" in screencastd.STREAM_KEYS
