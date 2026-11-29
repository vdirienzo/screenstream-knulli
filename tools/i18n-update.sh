#!/bin/bash
# ScreenStream - regenerates the template of translatable texts and updates the
# translations. Requires GNU gettext (xgettext, msgmerge, msgfmt) on the PC.
#
#   tools/i18n-update.sh
#
# 1. Pulls every text marked with tr("...") or N_("...") out of console/*.py into
#    console/locale/screenstream.pot (the template).
# 2. Merges the new ones into each console/locale/<lang>.po (msgmerge): the new
#    ones come out empty and the ones that changed come out as "fuzzy", ready to translate
#    in Poedit or Weblate.
# 3. Checks each catalog with msgfmt --check (formats, header).
#
# install.sh does NOT need any of this: it compiles the .po with tools/po2mo.py
# (standard library only).
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
LOC="$HERE/console/locale"
POT="$LOC/screenstream.pot"

cd "$HERE"
xgettext --language=Python --from-code=UTF-8 \
    --keyword=tr --keyword=N_ \
    --add-comments=TRANSLATORS: \
    --package-name=ScreenStream --package-version=0.4.0 \
    --msgid-bugs-address=https://github.com/vdirienzo/screenstream-knulli/issues \
    --copyright-holder="ScreenStream" \
    --sort-by-file --no-wrap \
    -o "$POT" console/*.py
# xgettext leaves the template's charset as CHARSET: it's UTF-8
sed -i 's/charset=CHARSET/charset=UTF-8/' "$POT"

for po in "$LOC"/*.po; do
    [ -e "$po" ] || continue
    msgmerge --quiet --update --backup=none --no-wrap "$po" "$POT"
    msgfmt --check --output-file=/dev/null "$po"
    printf '  %s: ' "$(basename "$po")"
    msgfmt --statistics --output-file=/dev/null "$po"
done
