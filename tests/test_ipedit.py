"""Tests del editor de la IP de destino.

Es logica pura (no toca pygame) para poder testearla en el PC de desarrollo.
"""

import ipedit


def test_parsea_una_ip():
    assert ipedit.parse_ip("192.168.100.215") == [192, 168, 100, 215]


def test_parsea_una_ip_invalida():
    assert ipedit.parse_ip("no-es-una-ip") is None
    assert ipedit.parse_ip("1.2.3") is None
    assert ipedit.parse_ip("1.2.3.4.5") is None
    assert ipedit.parse_ip("256.1.1.1") is None
    assert ipedit.parse_ip("") is None


def test_formatea_una_ip():
    assert ipedit.format_ip([192, 168, 100, 215]) == "192.168.100.215"


def test_suma_uno_a_un_octeto():
    assert ipedit.bump_octet("192.168.100.215", 3, 1) == "192.168.100.216"


def test_resta_uno_a_un_octeto():
    assert ipedit.bump_octet("192.168.100.215", 0, -1) == "191.168.100.215"


def test_los_octetos_no_se_salen_de_rango():
    assert ipedit.bump_octet("192.168.100.255", 3, 1) == "192.168.100.255"
    assert ipedit.bump_octet("192.168.100.0", 3, -1) == "192.168.100.0"


def test_una_ip_invalida_no_se_toca():
    assert ipedit.bump_octet("basura", 0, 1) == "basura"


def test_el_indice_se_ajusta_al_rango():
    assert ipedit.bump_octet("1.2.3.4", 9, 1) == "1.2.3.4"
    assert ipedit.bump_octet("1.2.3.4", -3, 1) == "1.2.3.4"
