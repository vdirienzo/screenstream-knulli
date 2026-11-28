"""Tests del banco de pruebas de latencia.

El banco se prueba en el PC de desarrollo (sin consola): `--dry-run` lista las
variantes sin tocar nada, que es lo que permite verificarlo en un test.
"""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BENCH = REPO / "tools" / "latency-bench.sh"


def run_bench(*args):
    return subprocess.run(
        [str(BENCH), *args],
        capture_output=True,
        text=True,
        timeout=60,
    ).stdout


def test_el_bench_existe():
    assert BENCH.exists(), "tools/latency-bench.sh no existe"


def test_bench_emite_una_fila_por_variante():
    out = run_bench("--variants", "gop4,gop6", "--dry-run")
    lines = [l for l in out.splitlines() if l.strip() and not l.startswith("#")]
    assert lines[0].split() == ["variante", "latencia_s", "bitrate_kbps", "fps"]
    assert len(lines) == 3          # cabecera + 2 variantes


def test_el_bench_rechaza_una_variante_desconocida():
    proc = subprocess.run(
        [str(BENCH), "--variants", "noexiste", "--dry-run"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode != 0
    assert "noexiste" in proc.stderr


def test_las_variantes_por_defecto_cubren_los_ejes_del_plan():
    out = run_bench("--dry-run")
    names = [l.split()[0] for l in out.splitlines() if l.strip() and not l.startswith("#")][1:]
    assert "gop6" in names
    assert any(n.startswith("realtimeoff_") for n in names)
    assert any(n.startswith("superfast_") for n in names)
    assert any(n.startswith("fps") for n in names)
