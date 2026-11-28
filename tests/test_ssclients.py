"""Tests de la deteccion del cliente conectado (parseo de /proc/net/tcp)."""

import ssclients

# Formato real de /proc/net/tcp:
#   sl  local_address rem_address   st tx_queue rx_queue ...
# La IP es hexadecimal en orden little-endian y el estado 01 es ESTABLISHED.
LINEA = ("  0: 0100007F:1F48 0100007F:C350 01 00000000:00000000 00:00000000 "
         "00000000     0        0  12345 1 000000 100 0 0 0 10 0\n")
LINEA_OTRO_PUERTO = ("  1: 0100007F:1388 0200007F:C350 01 00000000:00000000 "
                     "00:00000000 00000000     0        0  12346 1 000000 100 0 0 0 10 0\n")
LINEA_NO_ESTABLECIDA = ("  2: 0100007F:1F48 00000000:0000 0A 00000000:00000000 "
                        "00:00000000 00000000     0        0  12347 1 000000 100 0 0 0 10 0\n")


def test_peer_de_una_conexion_establecida():
    assert ssclients.peer_for_port(8008, LINEA) == "127.0.0.1"


def test_ignora_las_conexiones_de_otro_puerto():
    assert ssclients.peer_for_port(8008, LINEA_OTRO_PUERTO) is None


def test_ignora_las_conexiones_no_establecidas():
    assert ssclients.peer_for_port(8008, LINEA_NO_ESTABLECIDA) is None


def test_sin_conexion_devuelve_none():
    assert ssclients.peer_for_port(8008, "") is None


def test_decodifica_una_ip_real():
    # 192.168.100.215 -> el kernel lo imprime en little endian: D7 64 A8 C0
    # (verificado en /proc/net/tcp de la consola: D764A8C0 = 192.168.100.215)
    linea = ("  0: 0100007F:1F48 D764A8C0:C350 01 00000000:00000000 00:00000000 "
             "00000000     0        0  12345 1 000000 100 0 0 0 10 0\n")
    assert ssclients.peer_for_port(8008, linea) == "192.168.100.215"


def test_toma_la_primera_conexion_establecida():
    texto = LINEA_OTRO_PUERTO + LINEA
    assert ssclients.peer_for_port(8008, texto) == "127.0.0.1"
