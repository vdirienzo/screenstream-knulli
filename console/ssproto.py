#!/usr/bin/env python3
"""ScreenStream - protocolo del socket de control.

Un JSON por linea, delimitado por saltos de linea. El daemon responde con un
JSON por linea. Los errores de protocolo se responden con una linea de error
con "ok": false, sin cortar la conexion.

Vive en la consola en: /userdata/screenstream/ssproto.py
"""

import json


class ProtocolError(ValueError):
    """Peticion mal formada. El daemon responde con un error y sigue."""


def parse_request(line):
    """Convierte una linea en una peticion. Lanza ProtocolError si no vale."""
    text = str(line).strip()
    if not text:
        raise ProtocolError("peticion vacia")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ProtocolError("json invalido: %s" % (exc,))
    if not isinstance(data, dict):
        raise ProtocolError("la peticion no es un objeto")
    if "cmd" not in data:
        raise ProtocolError("falta 'cmd'")
    return data


def format_response(obj):
    """Serializa una respuesta en una sola linea terminada en \\n."""
    return json.dumps(obj) + "\n"
