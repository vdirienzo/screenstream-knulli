"""Tests of what each gamepad button does.

The table translates the button (inputmap name) into a navigation action;
what that action does depends on the screen (menu.py). It's kept apart from
the pygame app so it can be tested on a PC without pygame.
"""

import uiactions


def test_a_acepta_y_b_vuelve():
    assert uiactions.accion_de("a") == "accept"
    assert uiactions.accion_de("b") == "back"


def test_start_abre_los_ajustes():
    assert uiactions.accion_de("start") == "menu"


def test_select_y_fn_abren_la_ayuda():
    assert uiactions.accion_de("select") == "help"
    assert uiactions.accion_de("fn") == "help"


def test_y_alterna_el_diagnostico():
    assert uiactions.accion_de("y") == "diag"


def test_la_cruceta_navega():
    for direccion in ("up", "down", "left", "right"):
        assert uiactions.accion_de(direccion) == direccion


def test_los_gatillos_saltan_de_diez_en_diez():
    assert uiactions.accion_de("l1") == "page_prev"
    assert uiactions.accion_de("r1") == "page_next"
    assert uiactions.accion_de("l2") == "page_prev"
    assert uiactions.accion_de("r2") == "page_next"


def test_un_boton_sin_funcion_no_hace_nada():
    assert uiactions.accion_de("x") is None
    assert uiactions.accion_de("l3") is None
    assert uiactions.accion_de(None) is None
    assert uiactions.accion_de("inventado") is None


def test_todas_las_acciones_las_entiende_el_menu():
    import menu
    nav = menu.Nav()
    for accion in set(uiactions.ACCIONES.values()):
        nav.handle(accion, {"state": "off"}, ())   # doesn't blow up
