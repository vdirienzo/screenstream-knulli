#!/usr/bin/env python3
"""ScreenStream - compiles the .po catalogs to .mo (GNU gettext).

Standard library only: you can install without having GNU gettext on the PC.
It produces the same .mo that `msgfmt` does and it's read by the gettext
module on the console.

    python3 tools/po2mo.py console/locale <output_dir>

For each console/locale/<lang>.po it writes
<output_dir>/<lang>/LC_MESSAGES/screenstream.mo. Before compiling it checks the
catalog (missing translations, fuzzy entries, placeholders that don't match)
and fails if there's a problem: a half-done translation is not installed.
"""

import os
import re
import string
import struct
import sys

DOMAIN = "screenstream"

_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "\a",
            "b": "\b", "f": "\f", "v": "\v"}


def _unquote(texto):
    texto = texto.strip()
    if len(texto) < 2 or texto[0] != '"' or texto[-1] != '"':
        raise ValueError("malformed string in the .po: %r" % texto)
    return re.sub(r'\\(.)', lambda m: _ESCAPES.get(m.group(1), m.group(1)), texto[1:-1])


def parse_po(texto):
    """List of entries {'msgctxt', 'msgid', 'msgstr', 'flags'} of a .po."""
    entradas = []
    actual = None
    campo = None

    def cerrar():
        if actual is not None and actual.get("msgid") is not None:
            entradas.append(actual)

    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea:
            continue
        if linea.startswith("#~"):
            continue  # obsolete entry
        if linea.startswith("#"):
            if actual is not None and actual.get("msgstr") is not None:
                cerrar()
                actual = None
            if actual is None:
                actual = {"msgctxt": None, "msgid": None, "msgstr": None, "flags": set()}
            if linea.startswith("#,"):
                actual["flags"].update(f.strip() for f in linea[2:].split(","))
            continue
        palabra, _, resto = linea.partition(" ")
        if palabra in ("msgctxt", "msgid"):
            # a new entry starts if the previous one already had its msgstr
            if actual is not None and (actual.get("msgstr") is not None
                                       or (palabra == "msgctxt" and actual.get("msgid") is not None)):
                cerrar()
                actual = None
            if actual is None:
                actual = {"msgctxt": None, "msgid": None, "msgstr": None, "flags": set()}
            campo = palabra
            actual[campo] = _unquote(resto)
        elif palabra == "msgstr" or palabra.startswith("msgstr["):
            # plural forms: only the first one is kept (the panel doesn't use them)
            campo = "msgstr" if palabra in ("msgstr", "msgstr[0]") else None
            if campo:
                actual["msgstr"] = _unquote(resto)
        elif palabra == "msgid_plural":
            campo = None
        elif linea.startswith('"'):
            if campo:
                actual[campo] += _unquote(linea)
        else:
            raise ValueError("line not understood in the .po: %r" % linea)
    cerrar()
    for e in entradas:
        if e["msgstr"] is None:
            e["msgstr"] = ""
    return entradas


def _clave(entrada):
    if entrada["msgctxt"] is not None:
        return entrada["msgctxt"] + "\x04" + entrada["msgid"]
    return entrada["msgid"]


def compile_mo(entradas):
    """The .mo (GNU format, little-endian) with the translated, non-fuzzy entries."""
    mensajes = {}
    for e in entradas:
        cabecera = e["msgid"] == "" and e["msgctxt"] is None
        if not e["msgstr"]:
            continue
        if "fuzzy" in e["flags"] and not cabecera:
            continue
        mensajes[_clave(e).encode("utf-8")] = e["msgstr"].encode("utf-8")

    claves = sorted(mensajes)
    ids = strs = b""
    tablas = []
    for k in claves:
        tablas.append((len(ids), len(k), len(strs), len(mensajes[k])))
        ids += k + b"\0"
        strs += mensajes[k] + b"\0"
    inicio_ids = 7 * 4 + 16 * len(claves)
    inicio_strs = inicio_ids + len(ids)
    originales, traducciones = [], []
    for o1, l1, o2, l2 in tablas:
        originales += [l1, o1 + inicio_ids]
        traducciones += [l2, o2 + inicio_strs]
    cabecera = struct.pack("<Iiiiiii", 0x950412DE, 0, len(claves),
                           7 * 4, 7 * 4 + len(claves) * 8, 0, 0)
    offsets = originales + traducciones
    return cabecera + struct.pack("<%di" % len(offsets), *offsets) + ids + strs


def placeholders(texto):
    """The names of the {placeholders} of a text (str.format)."""
    nombres = set()
    for _, campo, _, _ in string.Formatter().parse(texto):
        if campo is not None:
            nombres.add(re.split(r"[.\[]", campo, maxsplit=1)[0])
    return nombres


def check(entradas):
    """Problems of a catalog: missing, fuzzy, placeholders that don't match."""
    problemas = []
    for e in entradas:
        if e["msgid"] == "" and e["msgctxt"] is None:
            continue
        if "fuzzy" in e["flags"]:
            problemas.append("fuzzy translation: %r" % e["msgid"])
        elif not e["msgstr"]:
            problemas.append("missing translation: %r" % e["msgid"])
        elif placeholders(e["msgid"]) != placeholders(e["msgstr"]):
            problemas.append("the placeholders don't match in %r: %s vs %s" % (
                e["msgid"], sorted(placeholders(e["msgid"])),
                sorted(placeholders(e["msgstr"]))))
    return problemas


def main(argv):
    if len(argv) != 3:
        sys.stderr.write("usage: po2mo.py <dir_with_po> <output_dir>\n")
        return 2
    origen, destino = argv[1], argv[2]
    fallos = 0
    for nombre in sorted(os.listdir(origen)):
        if not nombre.endswith(".po"):
            continue
        lang = nombre[:-3]
        with open(os.path.join(origen, nombre), encoding="utf-8") as fh:
            entradas = parse_po(fh.read())
        problemas = check(entradas)
        if problemas:
            fallos += 1
            for p in problemas:
                sys.stderr.write("%s: %s\n" % (nombre, p))
            continue
        carpeta = os.path.join(destino, lang, "LC_MESSAGES")
        os.makedirs(carpeta, exist_ok=True)
        with open(os.path.join(carpeta, DOMAIN + ".mo"), "wb") as fh:
            fh.write(compile_mo(entradas))
        print("  %s: %d texts" % (lang, len(entradas) - 1))
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
