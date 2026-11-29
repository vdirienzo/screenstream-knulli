# ScreenStream: settings menus and languages (i18n)

**Date:** 2026-11-28
**Status:** approach chosen by the user ("B, as you recommend"); implemented directly at their request.

## Intent

The console panel has to be usable by someone with no technical background. Today the five settings
(mode, destination, port, FPS, GOP) are a row at the bottom: ←→ chooses one and ↑↓ changes it
**instantly**, without showing the value. That's how the port moved from 8008 to 8006 on
2026-11-28 without the user noticing. Also, every text is in Spanish and hard-coded.

## Goals

1. Settings menus in the style of console UIs (vertical list, visible value, a line explaining the
   focused option, button prompts at the bottom). Nothing changes until A confirms; B always backs out.
2. Plain language for the basic user; the technical values (port, FPS, GOP) under **Advanced**.
3. i18n: **English (default)**, **Latin American Spanish (es-419)**, **Brazilian Portuguese
   (pt-BR)** and **French (fr)**. It follows the console's language and can be forced from the panel.

## Non-goals

- Translating the Ports description in EmulationStation (`gamelist.xml` has a single language).
- Translating the daemon's technical messages in its log: the panel translates them by `error_code`.
- Plural forms: the texts are written so they don't need them.

## Approaches considered

- **A) The five settings as they are, but clearer.** Less work, but a basic user still runs into
  "GOP" and "port". Rejected: it's exactly the trap that happened.
- **B) Plain language + Advanced (chosen).** Main menu: Connection, Destination, Quality, Language,
  Advanced. Port/FPS/GOP in numbers live in Advanced.

## Screens

```
Home                         Settings                      Picker (e.g. Quality)
ScreenStream   IP 192.168..  Settings                      Quality
┌──────────────────────────┐ ▶ Connection   UDP...      ›  ▶ ● Smooth
│ Streaming                │   Destination  192.168..   ›      Balanced
│ Sending to 192.168..     │   Quality      Smooth      ›      Light
│ 1376 kbps · 25 fps       │   Language     Automatic   ›  ─────────────
└──────────────────────────┘   Advanced                 ›  30 frames per second...
 Open in VLC  udp://@:8008   ─────────────                ─────────────
 ▶ Stop streaming            focused option, explained    (A) Choose  (B) Cancel
   Settings                  ─────────────
   How to watch              (A) Change  (B) Back
   Exit
 (A) Select (B) Exit (START) Settings
```

- **Home**: big status, destination, real bitrate/fps, URL for VLC, and a list: Start/Stop
  streaming (focused by default: A still turns it on and off as before), Settings, How to
  watch, Exit.
- **Settings**: Connection (UDP "Send to a device" / HTTP "Open from the TV" / TCP advanced),
  Destination (devices that have announced themselves + "Enter IP manually"; disabled outside UDP,
  explaining why), Quality (presets), Language (Automatic + the four, each written in its own
  language), Advanced.
- **Advanced**: Port (digit-by-digit editor, recommended 8008), FPS (list), Keyframes/GOP (list
  with the equivalent seconds), Restore recommended settings (with confirmation).
- **Editors** (IP and port): ←→ choose digit, ↑↓ change it, L1/R1 ±10, A saves, B cancels.

## Quality presets (from the latency bench)

The bench measured that GOP barely changes latency (4/6/12 → 0.98/0.97/0.97 s) and only changes
recovery after a loss (133/167/367 ms); FPS 30/24/20 trades smoothness against bitrate and CPU.

| Preset | fps | gop | keyframe |
|---|---|---|---|
| Smooth (default) | 30 | 6 | 0.2 s |
| Balanced | 24 | 6 | 0.25 s |
| Light | 20 | 10 | 0.5 s |

If the fps/gop pair matches no preset, the panel shows "Custom".

## Buttons

| Button | Action |
|---|---|
| A | accept |
| B | back (on Home: exit; the stream keeps going) |
| START | open/close Settings |
| SELECT / FN | how to watch it |
| Y | diagnostics (technical) |
| ↑↓ | move through the list / change the digit |
| ←→ | choose a digit in the editors |
| L1/R1 (L2/R2) | ±10 in the editors |

## i18n

- **GNU gettext**, the de facto standard: English msgids in the code (`tr("...")`, `N_("...")`
  for deferred texts), `console/locale/screenstream.pot` template generated with `xgettext`,
  `.po` per language (`es_419.po`, `pt_BR.po`, `fr.po`) editable with Poedit/Weblate.
- **Runtime:** the `gettext` module from the standard library on the console (`.mo`).
  `install.sh` compiles the `.po` → `.mo` with `tools/po2mo.py` (stdlib only: GNU
  gettext is not required in order to install). Without a `.mo`, it falls back to English.
- **Named placeholders** (`{port}`) so the translation can reorder them; the tests check that
  each translation has the same ones.
- **Language:** `language` setting in `config.json` (`auto` | `en` | `es-419` | `pt-BR` | `fr`).
  `auto` = `system.language` from `/userdata/system/knulli.conf` (ES does not pass `LANG` to the
  panel; measured), then `LANGUAGE`/`LC_ALL`/`LC_MESSAGES`/`LANG`, then English. Any `es_*` → es-419,
  `pt_*` → pt-BR, `fr_*` → fr.
- **Numbers:** decimal separator per CLDR (en and es-419 `.`, pt-BR and fr `,`).
- **Checks:** pseudo-localization (every visible text goes through the translator), complete
  catalogs with the same placeholders, `.pot` in sync with the code, and every screen in every
  language fits in 640×480 measured with the real DejaVu font.

## Daemon changes

- `set` accepts `{"cmd":"set","values":{...}}`: several keys at once and **a single** restart
  of the encoder (the quality preset changes fps and gop together). It only restarts if a value
  that affects the stream actually changed; `language` never restarts it.
- `status` adds `language` and `error_code` (`no_target`, `encoder_busy`, `port_busy`,
  `ffmpeg_failed`, `ffmpeg_exited`, `config_invalid`), which the panel translates.
