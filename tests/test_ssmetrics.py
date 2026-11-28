"""Tests de la lectura de las metricas de ffmpeg (fichero -progress)."""

import ssmetrics


def test_parse_progress():
    d = ssmetrics.parse_progress_text(
        "frame=90\nfps=30.00\nbitrate=3058.5kbits/s\ndup_frames=0\ndrop_frames=2\n"
        "out_time_us=3000000\n")
    assert d["frame"] == 90 and d["fps"] == 30.0
    assert d["bitrate_kbps"] == 3058.5 and d["drop_frames"] == 2


def test_parse_progress_ignora_claves_desconocidas():
    assert ssmetrics.parse_progress_text("frame=1\nstream_0_0_q=-1.0\n")["frame"] == 1


def test_las_claves_ausentes_valen_cero():
    d = ssmetrics.parse_progress_text("frame=7\n")
    assert d["fps"] == 0.0
    assert d["bitrate_kbps"] == 0.0
    assert d["dup_frames"] == 0
    assert d["drop_frames"] == 0


def test_bitrate_na_es_cero():
    d = ssmetrics.parse_progress_text("bitrate=N/A\n")
    assert d["bitrate_kbps"] == 0.0


def test_bitrate_en_kbits():
    d = ssmetrics.parse_progress_text("bitrate=1234kbits/s\n")
    assert d["bitrate_kbps"] == 1234.0


def test_read_progress_de_un_fichero_inexistente():
    assert ssmetrics.read_progress("/no/existe/progress.txt") == {}


def test_read_progress_de_un_fichero_real(tmp_path):
    p = tmp_path / "progress.txt"
    p.write_text("frame=120\nfps=30.00\nbitrate=2000.0kbits/s\n")
    d = ssmetrics.read_progress(str(p))
    assert d["frame"] == 120 and d["bitrate_kbps"] == 2000.0


def test_fps_con_valores_no_numericos():
    d = ssmetrics.parse_progress_text("fps=N/A\nframe=3\n")
    assert d["fps"] == 0.0 and d["frame"] == 3
