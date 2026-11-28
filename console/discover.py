#!/usr/bin/env python3
"""ScreenStream - descubrimiento automatico del cliente.

Escucha un paquete UDP en el puerto 8007 y recuerda la IP de quien se
anuncia, para enviarle el stream por unicast.

Por que hace falta: ffmpeg no puede hacer broadcast (no activa
SO_BROADCAST -> "Permission denied") y el multicast no atraviesa el IGMP
snooping de la mayoria de routers. El unicast a una IP concreta es lo unico
que funciona de forma fiable.

Anuncio desde el cliente (una vez):

    echo x | nc -u -w1 <IP_CONSOLA> 8007

En la consola vive en:  /userdata/screenstream/discover.py
"""

import os
import socket
import time

TARGET = "/userdata/screenstream/target"
PORT = 8007
LISTEN = "/var/run/screenstream.discover.pid"


def kill_encoder():
    """Mata los ffmpeg del encoder.

    NO usar 'pkill -f ffmpeg.*fbdev' desde aqui: el propio patron aparece en
    la linea de comandos del pkill y se mataria a si mismo. Se mata por PID
    leyendo /proc.
    """
    killed = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % entry, "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except Exception:
            continue
        if "ffmpeg" in cmd and "fbdev" in cmd:
            try:
                os.kill(int(entry), 9)
                killed += 1
            except Exception:
                pass
    return killed


def read_target():
    try:
        with open(TARGET) as fh:
            return fh.read().strip()
    except Exception:
        return ""


def write_target(ip):
    tmp = TARGET + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(ip)
    os.replace(tmp, TARGET)


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", PORT))
    sock.settimeout(5)

    with open(LISTEN, "w") as fh:
        fh.write(str(os.getpid()))
    print("screenstream: esperando clientes en udp/%d" % PORT, flush=True)

    while True:
        try:
            _data, addr = sock.recvfrom(2048)
        except socket.timeout:
            continue

        ip = addr[0]
        if ip == read_target():
            continue

        print("screenstream: cliente detectado %s -> destino unicast" % ip, flush=True)
        write_target(ip)
        killed = kill_encoder()
        print("screenstream: %d encoder(es) reiniciado(s)" % killed, flush=True)
        time.sleep(3)


if __name__ == "__main__":
    main()
