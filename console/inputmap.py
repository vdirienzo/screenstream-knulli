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

from i18n import N_

# Constantes de pygame (medidas en la consola: pygame 2.5.2).
JOY_AXISMOTION = 1536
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

# Como se llama en la consola cada boton (solo para el diagnostico).
ETIQUETAS_BOTON = {
    3: "A", 4: "B", 5: "Y", 6: "X", 7: "L1", 8: "R1", 9: "SELECT",
    10: "START", 11: "FN", 12: "L3", 13: "L2", 14: "R2", 15: "R3",
}

# Below this, an axis movement is noise (the stick at rest is never 0.0).
ZONA_MUERTA = 0.5

# The D-pad directions, for the diagnostics (translated on draw).
DIRECCIONES = {"up": N_("D-pad up"), "down": N_("D-pad down"),
               "left": N_("D-pad left"), "right": N_("D-pad right")}


def _hat_name(value):
    """Direccion de la cruceta a partir del valor del evento.

    En pygame 2 el hat llega como tupla (x, y): y positivo es ARRIBA y x
    negativo es IZQUIERDA (medido en la consola). En pygame 1 era una
    mascara SDL_HAT_*; se sigue aceptando por si acaso.
    """
    if value is None:
        return None
    if isinstance(value, (tuple, list)):
        if len(value) < 2:
            return None
        x, y = value[0], value[1]
        if y == 1:
            return "up"
        if y == -1:
            return "down"
        if x == 1:
            return "right"
        if x == -1:
            return "left"
        return None
    if isinstance(value, int):
        for mask, name in _HAT_PRIORITY:
            if value & mask:
                return name
    return None


def map_event(event_type, button, value, hat, swap_ab=False):
    """Devuelve el nombre de la accion, o None si el evento no es una accion.

    event_type: uno de los JOY_* de pygame
    button:    event.button (para JOYBUTTONDOWN)
    value:     event.value. En pygame 2 el evento de boton NO lo trae (None)
               y el de la cruceta es una tupla (x, y)
    hat:       event.hat
    swap_ab:   invierte confirmar y atras (red de seguridad si un firmware
               mapea A/B al reves)
    """
    if event_type == JOY_BUTTON_DOWN:
        # pygame 1 mandaba value=1 al pulsar y value=0 al soltar. En pygame 2
        # el atributo no existe: None significa "pulsado".
        if isinstance(value, int) and value == 0:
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


class Mandos:
    """Guarda los mandos abiertos mientras la app viva.

    En pygame 2, cuando el objeto Joystick se destruye, pygame cierra el mando
    (SDL_JoystickClose) y SDL deja de mandar sus eventos. Hacer
    "pygame.joystick.Joystick(i).init()" sin guardar el objeto lo cierra al
    acabar la linea: la app no oye ningun boton (medido en la consola: el
    proceso no tenia /dev/input/event1 abierto).

    abrir_joystick: pygame.joystick.Joystick (se inyecta para testearlo sin
    pygame).
    """

    def __init__(self, abrir_joystick):
        self._abrir_joystick = abrir_joystick
        self._abiertos = {}

    def abrir(self, indice):
        joy = self._abrir_joystick(indice)
        joy.init()
        # por instance_id: el mismo mando llega al arrancar y en JOYDEVICEADDED
        self._abiertos[joy.get_instance_id()] = joy
        return joy

    def __len__(self):
        return len(self._abiertos)


def describe_event(event_type, button=0, value=None, hat=0, axis=0, tr=None):
    """Describes the event in words: for the on-screen diagnostics.

    That way the button map can be checked on the console itself, without
    having to look at a log. tr translates it (by default, English).
    """
    if tr is None:
        tr = _sin_traducir
    if event_type == JOY_BUTTON_DOWN:
        etiqueta = ETIQUETAS_BOTON.get(button, "?")
        return tr("Button {n} ({label})").format(n=button, label=etiqueta)
    if event_type == JOY_HAT_MOTION:
        direccion = _hat_name(value)
        if direccion is None:
            return tr("D-pad centered")
        # whole texts, not fragments: each language puts the direction its own way
        return tr(DIRECCIONES[direccion])
    if event_type == JOY_AXISMOTION:
        # dead zone: the stick's noise is not a press
        try:
            if abs(float(value)) < ZONA_MUERTA:
                return ""
        except (TypeError, ValueError):
            return ""
        return tr("Axis {n} = {value}").format(n=axis, value=round(float(value), 2))
    return ""


def _sin_traducir(msgid):
    return msgid
