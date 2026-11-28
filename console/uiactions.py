#!/usr/bin/env python3
"""ScreenStream - que hace cada boton del mando.

Tabla pura (no importa pygame) para poder testearla en un PC normal. La
app pygame la consulta en vez de decidirlo en medio del bucle de eventos.

Vive en la consola en: /userdata/screenstream/uiactions.py
"""

# nombre del boton (el de inputmap) -> accion
ACCIONES = {
    "a": "toggle",        # encender / apagar el stream
    "b": "quit",          # salir a EmulationStation
    "start": "help",      # pantalla de ayuda
    "fn": "help",         # el boton de Funcion tambien
    "select": "diag",     # panel de diagnostico
    "y": "diag",          # el spec asigna Y al diagnostico
    "x": "edit_target",   # editor de la IP de destino
    "left": "prev",       # recorrer la fila de campos (horizontal)
    "right": "next",
    "up": "minus",        # cambiar el valor (vertical)
    "down": "plus",
    "l1": "minus",
    "r1": "plus",
    "l2": "minus",
    "r2": "plus",
    "l3": "minus",
    "r3": "plus",
}


def accion_de(nombre):
    """Devuelve la accion de un boton, o None si ese boton no hace nada."""
    if nombre is None:
        return None
    return ACCIONES.get(nombre)
