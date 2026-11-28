#!/usr/bin/env python3
"""ScreenStream - deteccion del cliente conectado.

Busca en /proc/net/tcp la conexion ESTABLISHED cuyo puerto local es el
nuestro y devuelve la IP del otro extremo. Sirve para saber a quien se le
esta mandando el stream sin meter el daemon en el camino de los datos.

Formato de /proc/net/tcp:

     sl  local_address rem_address   st tx_queue rx_queue ...
      8: D464A8C0:0016 D764A8C0:8E44 01 00000024:00000000 ...

La direccion es un u32 little endian impreso en hexadecimal: D764A8C0 son
192.168.100.215 (verificado en la consola). El estado 01 es ESTABLISHED.

Vive en la consola en: /userdata/screenstream/ssclients.py
"""

ESTABLISHED = "01"


def _ip_from_hex(hex_address):
    """'D764A8C0' -> '192.168.100.215'"""
    try:
        raw = bytes.fromhex(hex_address)
    except ValueError:
        return None
    if len(raw) != 4:
        return None
    return ".".join(str(b) for b in reversed(raw))


def peer_for_port(port, proc_net_tcp):
    """Devuelve la IP del peer de la conexion ESTABLISHED con ese puerto
    local, o None si no hay ninguna."""
    try:
        want = "%04X" % int(port)
    except (TypeError, ValueError):
        return None

    for line in str(proc_net_tcp).splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        local, remote, state = parts[1], parts[2], parts[3]
        if ":" not in local or ":" not in remote:
            continue
        local_ip, local_port = local.rsplit(":", 1)
        if local_port.upper() != want:
            continue
        if state != ESTABLISHED:
            continue
        ip = _ip_from_hex(remote.rsplit(":", 1)[0])
        if ip:
            return ip
    return None


def peer_from_proc(port, proc_net_tcp_path="/proc/net/tcp"):
    """Igual que peer_for_port pero leyendo el fichero del sistema."""
    try:
        with open(proc_net_tcp_path) as fh:
            return peer_for_port(port, fh.read())
    except OSError:
        return None
