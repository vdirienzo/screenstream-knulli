"""Tests of the panel's languages (i18n).

gettext: the .po files are the source (in the repo), install.sh compiles them to
.mo with tools/po2mo.py, and on the console the standard library's gettext
reads them. If something's missing, it falls back to English: the panel never
breaks because of a translation.
"""

import gettext

import i18n
import po2mo
import sscfg


# --- which language is chosen --------------------------------------------------


def test_los_idiomas_soportados_coinciden_con_la_config():
    assert ("auto",) + i18n.SUPPORTED == sscfg.LANGUAGES


def test_el_ingles_es_el_idioma_por_defecto():
    assert i18n.DEFAULT == "en"


def test_negocia_las_variantes_de_cada_idioma():
    assert i18n.negotiate("es_AR.UTF-8") == "es-419"
    assert i18n.negotiate("es_MX") == "es-419"
    assert i18n.negotiate("es_ES") == "es-419"   # the only Spanish available
    assert i18n.negotiate("pt_BR.UTF-8") == "pt-BR"
    assert i18n.negotiate("pt_PT") == "pt-BR"
    assert i18n.negotiate("fr_CA") == "fr"
    assert i18n.negotiate("fr-FR") == "fr"
    assert i18n.negotiate("en_GB") == "en"
    assert i18n.negotiate("es-419") == "es-419"
    assert i18n.negotiate("it_IT.UTF-8") == "it"
    assert i18n.negotiate("it_CH") == "it"
    assert i18n.negotiate("de_DE") == "de"
    assert i18n.negotiate("de_AT") == "de"
    assert i18n.negotiate("ru_RU.UTF-8") == "ru"


def test_un_idioma_sin_traduccion_no_se_negocia():
    assert i18n.negotiate("ja_JP") is None
    assert i18n.negotiate("nl_NL") is None


def test_hay_italiano_aleman_y_ruso():
    assert {"it", "de", "ru"} <= set(i18n.SUPPORTED)
    assert i18n.NAMES["it"] == "Italiano"
    assert i18n.NAMES["de"] == "Deutsch"
    assert i18n.NAMES["ru"] == "Русский"
    assert i18n.negotiate("C") is None
    assert i18n.negotiate("POSIX") is None
    assert i18n.negotiate("") is None
    assert i18n.negotiate(None) is None


def test_lee_el_idioma_de_knulli_conf(tmp_path):
    conf = tmp_path / "knulli.conf"
    conf.write_text("# ---- F - Language ----\n"
                    "## system.language=de_DE\n"
                    "system.language=pt_BR\n"
                    "system.timezone=America/Sao_Paulo\n")
    assert i18n.read_system_language([str(conf)]) == "pt_BR"


def test_si_no_hay_knulli_conf_no_revienta(tmp_path):
    assert i18n.read_system_language([str(tmp_path / "no-existe.conf")]) is None


def test_el_idioma_de_la_consola_manda_sobre_el_entorno(tmp_path):
    # ES launches the panel without LANG (measured), but if it ever passes
    # one, the language the user chose in KNULLI is still the one that counts
    conf = tmp_path / "knulli.conf"
    conf.write_text("system.language=fr_FR\n")
    assert i18n.system_language([str(conf)], {"LANG": "es_AR.UTF-8"}) == "fr"


def test_sin_knulli_conf_se_usa_el_entorno(tmp_path):
    nada = [str(tmp_path / "no-existe.conf")]
    assert i18n.system_language(nada, {"LANG": "es_AR.UTF-8"}) == "es-419"
    assert i18n.system_language(nada, {"LANGUAGE": "ja:fr", "LANG": "es_AR"}) == "fr"
    assert i18n.system_language(nada, {"LC_ALL": "pt_BR", "LANG": "fr_FR"}) == "pt-BR"


def test_un_idioma_de_consola_sin_traduccion_cae_al_ingles(tmp_path):
    conf = tmp_path / "knulli.conf"
    conf.write_text("system.language=ja_JP\n")
    assert i18n.system_language([str(conf)], {}) == "en"


def test_resolve_respeta_el_idioma_elegido_en_el_panel():
    assert i18n.resolve("fr", system="es-419") == "fr"
    assert i18n.resolve("auto", system="es-419") == "es-419"
    assert i18n.resolve(None, system="pt-BR") == "pt-BR"
    assert i18n.resolve("klingon", system="pt-BR") == "pt-BR"


def test_cada_idioma_se_nombra_en_su_propio_idioma():
    # the language picker shows "Français", not "French": whoever is lost in a
    # language they don't understand finds their own
    assert i18n.NAMES["fr"] == "Français"
    assert i18n.NAMES["pt-BR"].startswith("Português")
    assert i18n.NAMES["es-419"].startswith("Español")
    assert set(i18n.NAMES) == set(i18n.SUPPORTED)


# --- translating -------------------------------------------------------------

PO_FR = r'''# French
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\n"
"Language: fr\n"

msgid "Settings"
msgstr "Réglages"

#, python-brace-format
msgid "Port {port} is already in use."
msgstr "Le port {port} est déjà utilisé."

#, fuzzy
msgid "Exit"
msgstr "Sortir (à revoir)"

msgid "Back"
msgstr ""

msgid ""
"A long text "
"in two lines"
msgstr ""
"Un texte long "
"en deux lignes"
'''


def _catalogo(tmp_path, lang_dir="fr", texto=PO_FR):
    destino = tmp_path / lang_dir / "LC_MESSAGES"
    destino.mkdir(parents=True)
    entradas = po2mo.parse_po(texto)
    (destino / (i18n.DOMAIN + ".mo")).write_bytes(po2mo.compile_mo(entradas))
    return str(tmp_path)


def test_traduce_con_el_catalogo_compilado(tmp_path):
    tr = i18n.translator("fr", _catalogo(tmp_path))
    assert tr("Settings") == "Réglages"
    assert tr("Port {port} is already in use.").format(port=8008) == \
        "Le port 8008 est déjà utilisé."
    assert tr("A long text in two lines") == "Un texte long en deux lignes"


def test_lo_que_no_esta_traducido_sale_en_ingles(tmp_path):
    tr = i18n.translator("fr", _catalogo(tmp_path))
    assert tr("Back") == "Back"            # empty msgstr
    assert tr("Exit") == "Exit"            # fuzzy: gettext ignores it
    assert tr("Something new") == "Something new"


def test_sin_catalogo_sale_en_ingles(tmp_path):
    tr = i18n.translator("fr", str(tmp_path))
    assert tr("Settings") == "Settings"
    assert tr.lang == "fr"


def test_el_ingles_no_necesita_catalogo(tmp_path):
    tr = i18n.translator("en", str(tmp_path))
    assert tr("Settings") == "Settings"


def test_los_numeros_usan_la_coma_decimal_de_cada_idioma(tmp_path):
    # CLDR: en and es-419 use a point; pt-BR and fr, a comma
    assert i18n.translator("en", str(tmp_path)).number(0.25, 2) == "0.25"
    assert i18n.translator("es-419", str(tmp_path)).number(0.2) == "0.2"
    assert i18n.translator("pt-BR", str(tmp_path)).number(0.2) == "0,2"
    assert i18n.translator("fr", str(tmp_path)).number(0.5) == "0,5"
    # it, de and ru: a comma too
    for lang in ("it", "de", "ru"):
        assert i18n.translator(lang, str(tmp_path)).number(0.5) == "0,5", lang


# --- the compiler (tools/po2mo.py) ---------------------------------------------


def test_el_mo_lo_lee_el_gettext_estandar(tmp_path):
    ruta = tmp_path / "x.mo"
    ruta.write_bytes(po2mo.compile_mo(po2mo.parse_po(PO_FR)))
    with open(ruta, "rb") as fh:
        t = gettext.GNUTranslations(fh)
    assert t.gettext("Settings") == "Réglages"
    assert t.info()["language"] == "fr"


def test_el_parser_entiende_escapes_y_contexto():
    texto = r'''
msgctxt "button"
msgid "Back"
msgstr "Volver"

msgid "Say \"hi\"\n"
msgstr "Di \"hola\"\n"
'''
    entradas = {(e["msgctxt"], e["msgid"]): e for e in po2mo.parse_po(texto)}
    assert entradas[("button", "Back")]["msgstr"] == "Volver"
    assert entradas[(None, 'Say "hi"\n')]["msgstr"] == 'Di "hola"\n'


def test_placeholders():
    assert po2mo.placeholders("Port {port} of {ip}") == {"port", "ip"}
    assert po2mo.placeholders("No placeholders {{literal}}") == set()


def test_check_detecta_placeholders_que_no_coinciden():
    texto = '''
msgid "Port {port} is busy"
msgstr "El puerto {puerto} esta ocupado"
'''
    problemas = po2mo.check(po2mo.parse_po(texto))
    assert problemas and "port" in problemas[0]


def test_check_detecta_traducciones_que_faltan():
    texto = '''
msgid "Back"
msgstr ""
'''
    assert po2mo.check(po2mo.parse_po(texto))


def test_los_numeros_sin_ceros_de_mas(tmp_path):
    fr = i18n.translator("fr", str(tmp_path))
    assert fr.number(0.2, 2, trim=True) == "0,2"
    assert fr.number(1.0, 2, trim=True) == "1"
    assert fr.number(0.25, 2, trim=True) == "0,25"


def test_hay_nombre_corto_para_cada_idioma():
    assert set(i18n.SHORT_NAMES) == set(i18n.SUPPORTED)
    assert all("(" not in n for n in i18n.SHORT_NAMES.values())


def test_un_catalogo_corrupto_no_tumba_el_panel(tmp_path):
    # fallback=True only covers the missing catalog: a truncated .mo (an install
    # cut off halfway) raised at startup
    destino = tmp_path / "fr" / "LC_MESSAGES"
    destino.mkdir(parents=True)
    (destino / (i18n.DOMAIN + ".mo")).write_bytes(b"\xde\x12\x04\x95basura")
    tr = i18n.translator("fr", str(tmp_path))
    assert tr("Settings") == "Settings"
    assert tr.lang == "fr"


def test_system_conf_se_lee_al_llamar(tmp_path, monkeypatch):
    # the default path was captured when the function was defined: patching it
    # in a test (or in a port to another system) had no effect
    conf = tmp_path / "knulli.conf"
    conf.write_text("system.language=fr_FR\n")
    monkeypatch.setattr(i18n, "SYSTEM_CONF", (str(conf),))
    assert i18n.read_system_language() == "fr_FR"
    assert i18n.system_language(environ={}) == "fr"
