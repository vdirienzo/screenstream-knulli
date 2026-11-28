"""Tests de la entrada del menu Ports."""

import xml.etree.ElementTree as ET

import gamelist_entry


GAMELIST = """<?xml version="1.0"?>
<gameList>
\t<game id="123">
\t\t<path>./Cannonball.sh</path>
\t\t<name>Cannonball</name>
\t</game>
</gameList>
"""


def _escribe(tmp_path, contenido):
    p = tmp_path / "gamelist.xml"
    p.write_text(contenido, encoding="utf-8")
    return str(p)


def test_crea_la_entrada_si_no_existe(tmp_path):
    p = _escribe(tmp_path, GAMELIST)
    n = gamelist_entry.update(p)
    assert n == 1
    arbol = ET.parse(p).getroot()
    juego = [g for g in arbol.findall("game") if g.findtext("path") == "./ScreenStream.sh"]
    assert len(juego) == 1
    assert juego[0].findtext("name") == "ScreenStream"
    assert "COMO SE USA" in juego[0].findtext("desc")


def test_no_duplica_la_entrada(tmp_path):
    p = _escribe(tmp_path, GAMELIST)
    gamelist_entry.update(p)
    gamelist_entry.update(p)
    gamelist_entry.update(p)
    n = gamelist_entry.update(p)
    assert n == 1
    arbol = ET.parse(p).getroot()
    assert len(arbol.findall("game")) == 2      # el de Cannonball + el nuestro


def test_conserva_las_entradas_que_ya_habia(tmp_path):
    p = _escribe(tmp_path, GAMELIST)
    gamelist_entry.update(p)
    arbol = ET.parse(p).getroot()
    nombres = [g.findtext("name") for g in arbol.findall("game")]
    assert "Cannonball" in nombres
    assert "ScreenStream" in nombres


def test_el_xml_sigue_siendo_valido(tmp_path):
    p = _escribe(tmp_path, GAMELIST)
    gamelist_entry.update(p)
    ET.parse(p)          # si no es valido, lanza


def test_reemplaza_una_entrada_antigua_del_mismo_path(tmp_path):
    viejo = """<?xml version="1.0"?>
<gameList>
\t<game id="900001">
\t\t<path>./ScreenStream.sh</path>
\t\t<name>ScreenStream viejito</name>
\t</game>
</gameList>
"""
    p = _escribe(tmp_path, viejo)
    gamelist_entry.update(p)
    arbol = ET.parse(p).getroot()
    assert len(arbol.findall("game")) == 1
    assert arbol.find("game").findtext("name") == "ScreenStream"


def test_crea_el_fichero_si_no_existe(tmp_path):
    p = str(tmp_path / "nuevo.xml")
    n = gamelist_entry.update(p)
    assert n == 1
    ET.parse(p)
