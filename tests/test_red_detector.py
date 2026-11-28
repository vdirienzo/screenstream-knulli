"""Tests del detector de frames rojos.

El detector sustituye a un filtro `select` de ffmpeg porque el parser de
filtros se come un nivel de escape: las comas de la expresión parten la
expresión en trozos (comprobado en ffmpeg 9.x). Leyendo los frames crudos por
stdout no hay ambigüedad.
"""

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DETECTOR = REPO / "tools" / "red-detector.py"

W, H = 640, 480
FRAME = W * H * 3


def frame(color):
    return bytes(color) * (W * H)


def run_detector(payload, tmp_path):
    marker = tmp_path / "marker.txt"
    proc = subprocess.run(
        [sys.executable, str(DETECTOR), str(marker)],
        input=payload,
        capture_output=True,
        timeout=30,
    )
    return proc, marker


def test_detecta_el_frame_rojo(tmp_path):
    payload = frame((0, 128, 0)) + frame((255, 0, 0))
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 0, proc.stderr.decode()
    assert marker.read_text().strip() != ""
    assert float(marker.read_text().strip()) > 0


def test_detecta_un_rojo_no_exacto(tmp_path):
    # el framebuffer de la consola no da 255 exactos: la conversion entrega
    # 253. Un detector que compare al byte no detectaria nunca el marcador.
    payload = frame((0, 128, 0)) + frame((253, 0, 0))
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 0, proc.stderr.decode()
    assert marker.read_text().strip() != ""


def test_no_detecta_un_rojo_oscurecido(tmp_path):
    payload = frame((0, 128, 0)) + frame((120, 0, 0))
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 1
    assert not marker.exists()


def test_no_detecta_si_no_hay_rojo(tmp_path):
    payload = frame((0, 128, 0)) + frame((10, 20, 30))
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 1
    assert not marker.exists()


def test_escribe_la_marca_con_un_timestamp_reciente(tmp_path):
    payload = frame((255, 0, 0))
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 0
    ts = float(marker.read_text().strip())
    assert ts > 0
    # el timestamp es de ahora, no de la epoca
    assert ts > 1_600_000_000


def test_el_ultimo_frame_incompleto_no_cuenta(tmp_path):
    payload = frame((0, 128, 0)) + frame((255, 0, 0))[:100]
    proc, marker = run_detector(payload, tmp_path)
    assert proc.returncode == 1
    assert not marker.exists()
