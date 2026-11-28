"""Tests del mapa de entradas del mando.

La tabla sale de /usr/share/emulationstation/es_systems.cfg de la consola,
bloque "Anbernic RG40XX-H Controller": el campo `id` de ese fichero es el
indice de boton en SDL2, que es lo que reporta pygame.

KNULLI nombra los botones de cara por direccion, no por etiqueta impresa,
pero el driver mapea por etiqueta: el indice 3 es el boton impreso como "A"
(el mismo que confirma en EmulationStation).
"""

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


def test_un_evento_que_no_es_de_entrada_no_devuelve_accion():
    assert inputmap.map_event(inputmap.JOY_DEVICE_ADDED, 0, 0, 0, False) is None


def test_la_tabla_tiene_los_trece_botones_del_mando():
    # 4 caras + 2 hombreras + 4 gatillos + start + select + fn = 13
    assert len(inputmap.BUTTONS) == 13
