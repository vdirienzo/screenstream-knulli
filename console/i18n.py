#!/usr/bin/env python3
"""ScreenStream - languages of the panel (i18n).

GNU gettext, the de facto standard:
  - the msgids are the English texts, in the code: tr("Settings"), and N_("...")
    for the ones that are translated later (tables of options);
  - console/locale/screenstream.pot is the template (it's generated with
    tools/i18n-update.sh) and console/locale/<lang>.po the translations,
    editable with Poedit or Weblate;
  - install.sh compiles them to .mo with tools/po2mo.py and on the console they
    are read by the standard library's gettext module.

If a catalog or a translation is missing, the English text comes out: the panel
never breaks because of a translation.

Pure logic (doesn't import pygame), so it can be tested on the development PC.

Lives on the console at: /userdata/screenstream/i18n.py
"""

import gettext
import os

DOMAIN = "screenstream"
LOCALE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "locale")

DEFAULT = "en"
SUPPORTED = ("en", "es-419", "pt-BR", "fr", "it", "de", "ru")

# Each language named in its own language (in the picker the user finds their
# own even if the panel is in one they don't understand).
NAMES = {
    "en": "English",
    "es-419": "Español (Latinoamérica)",
    "pt-BR": "Português (Brasil)",
    "fr": "Français",
    "it": "Italiano",
    "de": "Deutsch",
    "ru": "Русский",
}

# Without the variant: for "Automatic (Español)" (no nested parentheses).
SHORT_NAMES = {"en": "English", "es-419": "Español", "pt-BR": "Português",
               "fr": "Français", "it": "Italiano", "de": "Deutsch", "ru": "Русский"}

# BCP 47 tag -> gettext catalog directory. English is the msgids themselves.
_CATALOGO = {"es-419": "es_419", "pt-BR": "pt_BR", "fr": "fr", "it": "it", "de": "de",
             "ru": "ru"}

# Decimal separator according to CLDR.
_DECIMAL = {"en": ".", "es-419": ".", "pt-BR": ",", "fr": ",", "it": ",", "de": ",",
            "ru": ","}

# Any variant of a language goes to the only translation of that language.
_POR_IDIOMA = {"en": "en", "es": "es-419", "pt": "pt-BR", "fr": "fr", "it": "it",
               "de": "de", "ru": "ru"}

# Where KNULLI (and Batocera, which it derives from) stores the system language.
SYSTEM_CONF = ("/userdata/system/knulli.conf", "/userdata/system/batocera.conf")


def negotiate(tag):
    """'es_AR.UTF-8' -> 'es-419', 'fr_CA' -> 'fr'. None if there's no translation."""
    if not tag:
        return None
    tag = str(tag).strip().split(".")[0].split("@")[0].replace("_", "-")
    if tag in SUPPORTED:
        return tag
    if tag.upper() in ("C", "POSIX"):
        return None
    return _POR_IDIOMA.get(tag.split("-")[0].lower())


def read_system_language(paths=None):
    """The value of system.language in knulli.conf (e.g. 'en_GB'), or None."""
    for path in SYSTEM_CONF if paths is None else paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for linea in fh:
                    linea = linea.strip()
                    if linea.startswith("system.language="):
                        valor = linea.split("=", 1)[1].strip()
                        if valor:
                            return valor
        except OSError:
            continue
    return None


def system_language(paths=None, environ=None):
    """The console's language, already negotiated. English if there's no translation.

    The one in knulli.conf goes first: ES launches the panel without LANG
    (measured on the console), and it's the one the user chose in the menu. Then
    the environment variables in the POSIX order.
    """
    env = os.environ if environ is None else environ
    candidatos = [read_system_language(paths)]
    candidatos += (env.get("LANGUAGE") or "").split(":")
    candidatos += [env.get("LC_ALL"), env.get("LC_MESSAGES"), env.get("LANG")]
    for candidato in candidatos:
        lang = negotiate(candidato)
        if lang:
            return lang
    return DEFAULT


def resolve(setting, system=None):
    """The panel's language: the chosen one, or the console's if 'auto'."""
    if setting in SUPPORTED:
        return setting
    return system if system in SUPPORTED else system_language()


class Translator:
    """tr(msgid) -> translated text. Plus the language's number format."""

    def __init__(self, lang, translations):
        self.lang = lang
        self._t = translations

    def __call__(self, msgid):
        return self._t.gettext(msgid)

    def number(self, value, decimals=1, trim=False):
        """0.25 -> '0,25' in pt-BR. With trim, without trailing zeros: 0.2 -> '0.2'."""
        texto = "%.*f" % (decimals, value)
        if trim and "." in texto:
            texto = texto.rstrip("0").rstrip(".")
        return texto.replace(".", _DECIMAL.get(self.lang, "."))


def translator(lang, localedir=LOCALE_DIR):
    """The language's Translator. Without a catalog (or in English), the msgids."""
    if lang not in SUPPORTED:
        lang = DEFAULT
    if lang == DEFAULT:
        return Translator(lang, gettext.NullTranslations())
    try:
        t = gettext.translation(DOMAIN, localedir, languages=[_CATALOGO[lang]],
                                fallback=True)
    except Exception:  # noqa: BLE001 - a corrupt .mo (OSError, struct, UnicodeError...)
        # a broken catalog is not a reason to leave the user without a panel
        t = gettext.NullTranslations()
    return Translator(lang, t)


def N_(msgid):
    """Marks a text for xgettext without translating it (it's translated on draw)."""
    return msgid
