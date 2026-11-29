"""Tests of the translation catalogs (console/locale).

The same as a CI with gettext checks, but without needing it installed:
  - every text marked in the code (tr/N_) is in the template (.pot);
  - every catalog translates every text, without "fuzzy" or empty entries;
  - each translation keeps the same {placeholders} as the original;
  - if there's GNU msgfmt, it validates them too (formats, header).
If something fails: run tools/i18n-update.sh and translate what's missing.
"""

import ast
import glob
import os
import shutil
import subprocess

import pytest

import i18n
import po2mo
import vistas

CONSOLE = os.path.join(vistas.RAIZ, "console")
POT = os.path.join(vistas.LOCALE_SRC, "screenstream.pot")
CATALOGOS = {"es-419": "es_419.po", "pt-BR": "pt_BR.po", "fr": "fr.po",
             "it": "it.po", "de": "de.po", "ru": "ru.po"}


def _marcados_en_el_codigo():
    """The literals of tr("...") and N_("...") in console/*.py (like xgettext)."""
    textos = set()
    for ruta in glob.glob(os.path.join(CONSOLE, "*.py")):
        with open(ruta, encoding="utf-8") as fh:
            arbol = ast.parse(fh.read())
        for nodo in ast.walk(arbol):
            if not isinstance(nodo, ast.Call) or not nodo.args:
                continue
            f = nodo.func
            nombre = f.id if isinstance(f, ast.Name) else (
                f.attr if isinstance(f, ast.Attribute) else None)
            arg = nodo.args[0]
            if nombre in ("tr", "N_") and isinstance(arg, ast.Constant) \
                    and isinstance(arg.value, str):
                textos.add(arg.value)
    return textos


def _msgids(ruta):
    with open(ruta, encoding="utf-8") as fh:
        return {e["msgid"]: e for e in po2mo.parse_po(fh.read()) if e["msgid"]}


def test_hay_un_catalogo_por_idioma():
    assert set(CATALOGOS) == set(i18n.SUPPORTED) - {i18n.DEFAULT}
    for nombre in CATALOGOS.values():
        assert os.path.exists(os.path.join(vistas.LOCALE_SRC, nombre)), nombre


def test_la_plantilla_esta_al_dia_con_el_codigo():
    en_codigo = _marcados_en_el_codigo()
    en_pot = set(_msgids(POT))
    assert en_codigo - en_pot == set(), "missing from the .pot: run tools/i18n-update.sh"
    assert en_pot - en_codigo == set(), "left over in the .pot: run tools/i18n-update.sh"


@pytest.mark.parametrize("lang", sorted(CATALOGOS))
def test_el_catalogo_traduce_todo(lang):
    ruta = os.path.join(vistas.LOCALE_SRC, CATALOGOS[lang])
    entradas = _msgids(ruta)
    faltan = set(_msgids(POT)) - set(entradas)
    assert not faltan, "%s: missing %r" % (lang, sorted(faltan))
    sobran = set(entradas) - set(_msgids(POT))
    assert not sobran, "%s: texts that are no longer in the code %r" % (lang, sorted(sobran))
    with open(ruta, encoding="utf-8") as fh:
        problemas = po2mo.check(po2mo.parse_po(fh.read()))
    assert not problemas, "%s: %s" % (lang, problemas)


@pytest.mark.parametrize("lang", sorted(CATALOGOS))
def test_la_cabecera_declara_idioma_y_utf8(lang):
    with open(os.path.join(vistas.LOCALE_SRC, CATALOGOS[lang]), encoding="utf-8") as fh:
        cabecera = [e for e in po2mo.parse_po(fh.read()) if e["msgid"] == ""][0]["msgstr"]
    assert "charset=UTF-8" in cabecera
    assert "Language: %s" % CATALOGOS[lang][:-3] in cabecera


@pytest.mark.parametrize("lang", sorted(CATALOGOS))
def test_se_traduce_de_verdad(lang):
    tr = vistas.traductor(lang)
    assert tr("Settings") != "Settings"
    assert tr("Port {port} is already in use.").format(port=8008).count("8008") == 1


@pytest.mark.skipif(shutil.which("msgfmt") is None, reason="no GNU gettext")
@pytest.mark.parametrize("lang", sorted(CATALOGOS))
def test_msgfmt_los_da_por_buenos(lang):
    ruta = os.path.join(vistas.LOCALE_SRC, CATALOGOS[lang])
    r = subprocess.run(["msgfmt", "--check", "--output-file=/dev/null", ruta],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
