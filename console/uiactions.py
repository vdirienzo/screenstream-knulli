#!/usr/bin/env python3
"""ScreenStream - what each gamepad button does.

Pure table (doesn't import pygame) so it can be tested on a normal PC. It
translates the button (inputmap name) into a navigation action; what that
action does depends on the screen, and menu.py decides it.

Lives on the console at: /userdata/screenstream/uiactions.py
"""

# button name (inputmap's) -> navigation action
ACCIONES = {
    "a": "accept",        # select / confirm
    "b": "back",          # back out without touching anything (on Home: exit)
    "start": "menu",      # open / close Settings
    "select": "help",     # how to watch it on the TV
    "fn": "help",         # the Function button too
    "y": "diag",          # technical diagnostics
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "l1": "page_prev",    # in the editors: -10
    "r1": "page_next",    # in the editors: +10
    "l2": "page_prev",
    "r2": "page_next",
}


def accion_de(nombre):
    """Returns the action of a button, or None if that button does nothing."""
    if nombre is None:
        return None
    return ACCIONES.get(nombre)
