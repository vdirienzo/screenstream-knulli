"""Tests del mapa de entradas del mando.

La tabla sale de /usr/share/emulationstation/es_systems.cfg de la consola,
bloque "Anbernic RG40XX-H Controller": el campo `id` de ese fichero es el
indice de boton en SDL2, que es lo que reporta pygame.

KNULLI nombra los botones de cara por direccion, no por etiqueta impresa,
pero el driver mapea por etiqueta: el indice 3 es el boton impreso como "A"
(el mismo que confirma en EmulationStation).
"""

import gc
import weakref

import inputmap


def test_boton_a_por_defecto():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 1, 0, False) == "a"


def test_boton_b():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 4, 1, 0, False) == "b"


def test_swap_ab_invierte_confirmar_y_salir():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 4, 1, 0, True) == "a"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 1, 0, True) == "b"


def test_cruceta_es_hat():
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, 1, 0, False) == "up"
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, 4, 0, False) == "down"


def test_soltar_el_boton_no_es_una_accion():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, 0, 0, False) is None


def test_otros_botones():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 10, 1, 0, False) == "start"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 9, 1, 0, False) == "select"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 11, 1, 0, False) == "fn"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 13, 1, 0, False) == "l2"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 14, 1, 0, False) == "r2"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 7, 1, 0, False) == "l1"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 8, 1, 0, False) == "r1"


def test_un_boton_desconocido_no_devuelve_accion():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 16, 1, 0, False) is None


# --- pygame 2 en la consola real -------------------------------------------
# Medido en la RG40XX-H con pygame 2.5.2:
#   - el evento JOYBUTTONDOWN NO tiene atributo 'value' (en pygame 1 valia 1)
#   - el evento JOYHATMOTION trae 'value' como tupla (x, y), no como mascara
# Con la semantica de pygame 1, la app descartaba TODOS los botones (el
# value ausente se leia como 0) y la cruceta reventaba con TypeError.


def test_pygame2_no_trae_el_valor_del_boton():
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 3, None, 0, False) == "a"
    assert inputmap.map_event(inputmap.JOY_BUTTON_DOWN, 10, None, 0, False) == "start"


def test_la_cruceta_llega_como_tupla():
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (0, 1), 0, False) == "up"
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (0, -1), 0, False) == "down"
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (-1, 0), 0, False) == "left"
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (1, 0), 0, False) == "right"


def test_la_cruceta_al_centro_no_hace_nada():
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (0, 0), 0, False) is None


def test_la_cruceta_en_diagonal_no_revienta():
    # antes esto reventaba: la mascara es un entero y la tupla no
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (1, 1), 0, False) in (
        "up", "right")
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, (-1, -1), 0, False) in (
        "down", "left")


def test_un_valor_imposible_no_hace_nada():
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, "nada", 0, False) is None
    assert inputmap.map_event(inputmap.JOY_HAT_MOTION, 0, None, 0, False) is None


def test_describe_event_enseña_el_boton():
    assert inputmap.describe_event(inputmap.JOY_BUTTON_DOWN, 3, None, 0) == "Button 3 (A)"


def test_describe_event_enseña_la_direccion():
    assert inputmap.describe_event(inputmap.JOY_HAT_MOTION, 0, (0, 1), 0) == "D-pad up"
    assert inputmap.describe_event(inputmap.JOY_HAT_MOTION, 0, (0, -1), 0) == "D-pad down"
    assert inputmap.describe_event(inputmap.JOY_HAT_MOTION, 0, (0, 0), 0) == "D-pad centered"


def test_describe_event_pasa_por_el_traductor():
    class Pseudo:
        def __call__(self, msgid):
            return "<" + msgid + ">"
    texto = inputmap.describe_event(inputmap.JOY_HAT_MOTION, 0, (0, 1), 0, tr=Pseudo())
    assert texto == "<D-pad up>"


def test_un_evento_que_no_es_de_entrada_no_devuelve_accion():
    assert inputmap.map_event(inputmap.JOY_DEVICE_ADDED, 0, 0, 0, False) is None


def test_la_tabla_tiene_los_trece_botones_del_mando():
    # 4 caras + 2 hombreras + 4 gatillos + start + select + fn = 13
    assert len(inputmap.BUTTONS) == 13


# --- el mando tiene que seguir abierto --------------------------------------
# Medido en la RG40XX-H (pygame 2.5.2): al destruirse el objeto Joystick,
# pygame cierra el mando (SDL_JoystickClose) y SDL deja de mandar sus eventos.
# ui.py hacia "pygame.joystick.Joystick(i).init()" sin guardar el objeto: el
# proceso no tenia /dev/input/event1 abierto y la app no oia ningun boton.


def _pygame_falso():
    """Imita a pygame.joystick.Joystick en pygame 2.

    Devuelve el mismo objeto para el mismo mando mientras siga vivo (pygame
    lleva una lista que NO retiene el objeto) y cierra el mando al destruirlo.
    """
    abiertos = set()
    vivos = weakref.WeakValueDictionary()

    class _Joystick:
        def __init__(self, indice):
            self.indice = indice

        def init(self):
            abiertos.add(self.indice)

        def get_instance_id(self):
            return 100 + self.indice

        def __del__(self):
            abiertos.discard(self.indice)

    def joystick(indice):
        joy = vivos.get(indice)
        if joy is None:
            joy = _Joystick(indice)
            vivos[indice] = joy
        return joy

    return joystick, abiertos


def test_el_falso_reproduce_la_trampa_de_pygame():
    # el patron antiguo: el mando se cierra en cuanto acaba la linea
    joystick, abiertos = _pygame_falso()
    joystick(0).init()
    gc.collect()
    assert abiertos == set()


def test_el_mando_sigue_abierto_despues_de_abrirlo():
    joystick, abiertos = _pygame_falso()
    mandos = inputmap.Mandos(joystick)
    mandos.abrir(0)
    gc.collect()
    assert abiertos == {0}


def test_abrir_otra_vez_el_mismo_mando_no_lo_cierra():
    # al arrancar se abre a mano y ademas llega JOYDEVICEADDED del mismo mando
    joystick, abiertos = _pygame_falso()
    mandos = inputmap.Mandos(joystick)
    mandos.abrir(0)
    mandos.abrir(0)
    gc.collect()
    assert abiertos == {0}
    assert len(mandos) == 1


def test_el_ruido_del_stick_no_se_describe():
    # with diagnostics on, each axis twitch changed the text and forced a redraw of
    # fb0 (1.2 MB) on every pass of the loop
    assert inputmap.describe_event(inputmap.JOY_AXISMOTION, axis=0, value=0.0039) == ""
    assert inputmap.describe_event(inputmap.JOY_AXISMOTION, axis=0, value=-0.2) == ""
    assert inputmap.describe_event(inputmap.JOY_AXISMOTION, axis=1, value=0.98) == "Axis 1 = 0.98"
