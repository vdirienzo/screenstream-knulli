#!/usr/bin/env python3
"""ScreenStream - editor de la IP de destino.

Logica pura: edita los cuatro octetos de una IP. Vive aparte para que se
pueda testear sin pygame (el PC de desarrollo no lo tiene).

Se usa desde la UI cuando se pulsa X sobre el campo DESTINO: izquierda y
derecha eligen octeto, arriba y abajo lo suben o lo bajan, A confirma y
B cancela.

Vive en la consola en: /userdata/screenstream/ipedit.py
"""


def parse_ip(ip):
    """'192.168.100.215' -> [192, 168, 100, 215]. None si no es una IPv4."""
    texto = str(ip).strip()
    partes = texto.split(".")
    if len(partes) != 4:
        return None
    octetos = []
    for parte in partes:
        if not parte.isdigit() or len(parte) > 3:
            return None
        valor = int(parte)
        if not 0 <= valor <= 255:
            return None
        octetos.append(valor)
    return octetos


def format_ip(octetos):
    return ".".join(str(o) for o in octetos)


def bump_octet(ip, index, delta):
    """Suma delta a un octeto de la IP. Si la IP no es valida, se devuelve
    tal cual. El indice se recorta al rango."""
    octetos = parse_ip(ip)
    if octetos is None:
        return str(ip)
    try:
        i = int(index)
    except (TypeError, ValueError):
        return str(ip)
    if not 0 <= i <= 3:
        return str(ip)
    octetos[i] = max(0, min(255, octetos[i] + int(delta)))
    return format_ip(octetos)
