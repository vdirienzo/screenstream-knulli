"""Tests of the Wi-Fi power save control (sswifi.py).

Measured on the RG40XX-H (RTL8821CS): TCP console->PC 10-16 Mbps with power
save on (the default) and 27-28 Mbps with it off, at the same PHY rate.
`iw` is faked: on the PC there is neither the interface nor permissions.
"""

import subprocess
import types

import sswifi


def _run(salida="", rc=0, excepcion=None, llamadas=None):
    def run(argv, **kw):
        if llamadas is not None:
            llamadas.append(argv)
        if excepcion:
            raise excepcion
        return types.SimpleNamespace(returncode=rc, stdout=salida, stderr="")
    return run


def test_lee_el_ahorro_de_energia():
    assert sswifi.get_power_save("wlan0", _run("Power save: on\n")) is True
    assert sswifi.get_power_save("wlan0", _run("Power save: off\n")) is False


def test_sin_iw_no_se_sabe():
    assert sswifi.get_power_save("wlan0", _run(excepcion=FileNotFoundError())) is None
    assert sswifi.get_power_save("wlan0", _run(rc=1)) is None
    assert sswifi.get_power_save("wlan0", _run(excepcion=subprocess.TimeoutExpired("iw", 3))) is None
    assert sswifi.get_power_save("wlan0", _run("algo raro")) is None


def test_cambia_el_ahorro_de_energia():
    llamadas = []
    assert sswifi.set_power_save("wlan0", False, _run(llamadas=llamadas)) is True
    assert llamadas == [["iw", "dev", "wlan0", "set", "power_save", "off"]]
    assert sswifi.set_power_save("wlan0", True, _run(rc=1)) is False
    assert sswifi.set_power_save("wlan0", True, _run(excepcion=OSError())) is False


def test_encuentra_la_interfaz_inalambrica(tmp_path):
    (tmp_path / "lo").mkdir()
    (tmp_path / "eth0").mkdir()
    (tmp_path / "wlan0" / "wireless").mkdir(parents=True)
    assert sswifi.wireless_iface(str(tmp_path)) == "wlan0"


def test_encuentra_la_interfaz_renombrada(tmp_path):
    # install.sh already deals with 'rename_wlan0': it's how some images name it
    (tmp_path / "rename_wlan0" / "phy80211").mkdir(parents=True)
    assert sswifi.wireless_iface(str(tmp_path)) == "rename_wlan0"


def test_sin_wifi_no_hay_interfaz(tmp_path):
    (tmp_path / "lo").mkdir()
    assert sswifi.wireless_iface(str(tmp_path)) is None
    assert sswifi.wireless_iface(str(tmp_path / "no-existe")) is None
