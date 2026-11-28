#!/usr/bin/env python3
"""ScreenStream - mapa de entradas del mando.

Traduce los eventos de pygame a nombres de accion. Es logica pura (no importa
pygame) para poder testearla en el PC de desarrollo.

De donde sale la tabla: /usr/share/emulationstation/es_input.cfg de la consola,
bloque "Anbernic RG40XX-H Controller". Segun la wiki de Batocera, el campo
`id` de ese fichero es el indice de boton en SDL2, que es lo que pygame
reporta como event.button.

KNULLI nombra los botones de cara por direccion (X=norte, A=este, B=sur,
Y=oeste) y no por la etiqueta impresa, pero el driver del fabricante mapea
por etiqueta: el indice 3 es el boton impreso como "A", el mismo que
confirma en EmulationStation. Por eso la UI usa esa tabla y no la del
kernel en crudo.

Vive en la consola en: /userdata/screenstream/inputmap.py
"""

# Constantes de pygame (medidas en la consola: pygame 2.5.2).
JOY_HAT_MOTION = 1538
JOY_BUTTON_DOWN = 1539
JOY_BUTTON_UP = 1540
JOY_DEVICE_ADDED = 1541

# Indice de boton SDL2 -> nombre de accion.
BUTTONS = {
    3: "a",        # A (este)  - confirmar
    4: "b",        # B (sur)   - atras
    5: "y",        # Y (oeste)
    6: "x",        # X (norte)
    7: "l1",       # L1
    8: "r1",       # R1
    9: "select",
    10: "start",
    11: "fn",      # boton de Funcion (turbo)
    12: "l3",
    13: "l2",
    14: "r2",
    15: "r3",
}

# Valor del hat (SDL_HAT_*) -> direccion.
HAT = {1: "up", 2: "right", 4: "down", 8: "left"}
_HAT_PRIORITY = ((1, "up"), (2, "right"), (4, "down"), (8, "left"))


def _hat_name(value):
    if value in HAT:
        return HAT[value]
    for mask, name in _HAT_PRIORITY:
        if value & mask:
            return name
    return None


def map_event(event_type, button, value, hat, swap_ab=False):
    """Devuelve el nombre de la accion, o None si el evento no es una accion.

    event_type: uno de los JOY_* de pygame
    button:    event.button (para JOYBUTTONDOWN)
    value:     event.value (1 = pulsado; en el hat, la mascara de direccion)
    hat:       event.hat
    swap_ab:   invierte confirmar y atras (red de seguridad si un firmware
               mapea A/B al reves)
    """
    if event_type == JOY_BUTTON_DOWN:
        if value != 1:
            return None
        name = BUTTONS.get(button)
    elif event_type == JOY_HAT_MOTION:
        name = _hat_name(value)
    else:
        return None

    if name is None:
        return None
    if swap_ab:
        if name == "a":
            name = "b"
        elif name == "b":
            name = "a"
    return name
