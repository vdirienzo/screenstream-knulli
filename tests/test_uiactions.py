"""Tests del despacho de acciones de la interfaz.

La tabla de acciones vive aparte de la app pygame para que se pueda testear
en un PC sin pygame (que es donde se corre la suite).
"""

import uiactions


def test_a_enciende_y_apaga():
    assert uiactions.accion_de("a") == "toggle"


def test_b_sale():
    assert uiactions.accion_de("b") == "quit"


def test_start_abre_la_ayuda():
    assert uiactions.accion_de("start") == "help"


def test_el_boton_de_funcion_tambien_abre_la_ayuda():
    assert uiactions.accion_de("fn") == "help"


def test_y_abre_el_diagnostico():
    # segun el spec: Y (oeste) alterna el panel de diagnostico
    assert uiactions.accion_de("y") == "diag"


def test_select_also_alterna_el_diagnostico():
    assert uiactions.accion_de("select") == "diag"


def test_x_abre_el_editor_del_destino():
    assert uiactions.accion_de("x") == "edit_target"


def test_las_flechas_izquierda_y_derecha_recorren_los_campos():
    # los campos estan en una fila horizontal al pie del panel
    assert uiactions.accion_de("left") == "prev"
    assert uiactions.accion_de("right") == "next"


def test_arriba_y_abajo_cambian_el_valor():
    assert uiactions.accion_de("up") == "minus"
    assert uiactions.accion_de("down") == "plus"


def test_los_gatillos_tambien_cambian_el_valor():
    assert uiactions.accion_de("l1") == "minus"
    assert uiactions.accion_de("r1") == "plus"
    assert uiactions.accion_de("l2") == "minus"
    assert uiactions.accion_de("r2") == "plus"


def test_una_accion_desconocida_no_hace_nada():
    assert uiactions.accion_de("") is None
    assert uiactions.accion_de(None) is None
    assert uiactions.accion_de("inventado") is None


def test_todas_las_acciones_conocidas_estan_cubiertas():
    import inputmap
    for indice in inputmap.BUTTONS:
        nombre = inputmap.BUTTONS[indice]
        assert uiactions.accion_de(nombre) is not None, nombre
