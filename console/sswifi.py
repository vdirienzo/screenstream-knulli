#!/usr/bin/env python3
"""ScreenStream - Wi-Fi power save.

Measured on the RG40XX-H (RTL8821CS over SDIO, 5 GHz, PHY 434 Mbit/s): TCP
console -> PC gives 10-16 Mbps with power save on (as KNULLI leaves it) and
27-28 Mbps with it off. Power save puts the radio to sleep between beacons:
less throughput and more jitter. The daemon turns it off while streaming and
restores it afterwards.

`iw` is the standard nl80211 tool; if it isn't there or fails, None/False is
returned and the stream carries on as if nothing happened.

Lives on the console at: /userdata/screenstream/sswifi.py
"""

import os
import subprocess

TIMEOUT = 3


def wireless_iface(sys_class_net="/sys/class/net"):
    """The first wireless interface (wlan0, rename_wlan0...), or None."""
    try:
        nombres = sorted(os.listdir(sys_class_net))
    except OSError:
        return None
    for nombre in nombres:
        base = os.path.join(sys_class_net, nombre)
        if os.path.isdir(os.path.join(base, "wireless")) or \
                os.path.exists(os.path.join(base, "phy80211")):
            return nombre
    return None


def _iw(argv, run):
    try:
        r = run(["iw"] + argv, capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return r if r.returncode == 0 else None


def get_power_save(iface, run=subprocess.run):
    """True / False according to `iw dev <iface> get power_save`; None if it's not known."""
    r = _iw(["dev", iface, "get", "power_save"], run)
    if r is None:
        return None
    texto = (r.stdout or "").lower()
    if "power save: on" in texto:
        return True
    if "power save: off" in texto:
        return False
    return None


def set_power_save(iface, on, run=subprocess.run):
    """Turns power save on or off. True if iw accepted it."""
    return _iw(["dev", iface, "set", "power_save", "on" if on else "off"], run) is not None
