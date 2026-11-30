# Gap analysis — diseño v0.3.0 contra el hardware real

**Fecha:** 2026-11-28
**Alcance:** verificar cada suposición del spec contra la RG40XX-H real antes de implementar.
**Método:** sondeos de solo lectura por SSH + pruebas controlada (pygame, ffmpeg, ES).

---

## Resumen

| # | Suposición del spec | Resultado | Acción |
|---|---|---|---|
| G1 | "ES libera la pantalla durante un port" | **Verificada** | ninguna |
| G2 | "El daemon reparte el MPEG-TS (está en el camino de datos)" | **Incorrecta y perjudicial** | **rediseño**: el daemon queda fuera del camino de datos |
| G3 | "Las métricas salen de parsear el MPEG-TS" | superseded | **`-progress` de ffmpeg** |
| G4 | "El mapa de botones del mando" | **RESUELTO por documentación** | tabla congelada desde `es_input.cfg` |
| G5 | "El stream sobrevive a un reinicio de la consola" | **Falso** | corregir el spec |
| G6 | `preset` en `config.json` pero no en las claves de `set` | Inconsistencia | corregir |
| G7 | HTTP con varios clientes | **No es posible** sin el daemon en el camino | 1 cliente siempre |
| G8 | "Editar la IP de destino desde la UI" | **No resuelto** | editor numérico con D-pad |
| G9 | Mecanismo nativo de hooks (`ports_hooks.sh`) | **Descubierto, no usado** | fuera de alcance, anotado |
| G10 | Coste de CPU de la UI sobre fb0 | **Medido (2026-11-29): 2 % de un núcleo** | cerrado: el panel no abre el mixer de audio que no usa, y el banco ya lo muestrea |
| G11 | Typo "condiciones reales" en chino | Cosmético | corregido |

## G1 — ES y la UI se pelean por el framebuffer → **VERIFICADO, sin riesgo**

**Suposición:** el spec asumía que al lanzar un port desde ES, ES libera la pantalla.

**Medición:** app pygame que alterna rojo/azul puro cada segundo, con ES vivo, capturando `fb0` 6
veces:

```
captura 1: RGB=  0   0 255     ← azul puro
captura 2: RGB=254   0   0     ← rojo puro
captura 3: RGB=254   0   0
captura 4: RGB=254   0   0
captura 5: RGB=  0   0 255
captura 6: RGB=  0   0 255
```

El color medio de cada captura es **exactamente** el de la app, sin mezcla con el menú de ES → ES no
repinta mientras corre la app. En Batocera, `emulationstation` (servicio) llama a `emulatorlauncher`
y **deinit del window** antes de lanzar.

**Matiz:** la prueba se hizo lanzando la app por fuera de ES. Queda por verificar el flujo real
(lanzar desde el menú) en la fase de pruebas, pero el mecanismo está confirmado.

**Acción:** ninguna. El riesgo "la UI parpadea" del §12 del spec queda descartado.

---

## G2 — El daemon en el camino de datos: **rediseño necesario**

**Suposición del spec (§5):** "el daemon lee el MPEG-TS de ffmpeg y lo reparte" para conocer bytes,
frames y cliente.

**Problemas que introduce:**

1. **Latencia extra.** ffmpeg escribe a stdout y el daemon reenvía. El pipe tiene **64 KB**; a
   3 Mbit/s eso son ~170 ms de búfer potencial entre el encoder y la red.
2. **Riesgo de corrupción.** El daemon tendría que trocear y reensamblar paquetes MPEG-TS de 188
   bytes. Un error de troceado = stream corrupto.
3. **Complejidad innecesaria** para una métrica.

**Solución encontrada:** ffmpeg puede escribir directamente al transporte (como en v0.2.0) y, al
mismo tiempo, **emitir sus propias métricas** con `-progress`:

```
$ ffmpeg ... -progress /tmp/prog.txt -f null -
frame=90
fps=0.00
bitrate=N/A
out_time_us=3000000
dup_frames=0
drop_frames=0
speed=  17x
```

**Decisión: el daemon NO toca los datos.** ffmpeg escribe directo al socket (cero latencia añadida,
cero riesgo de corrupción) y el daemon lee `-progress` para las métricas. El daemon sigue siendo el
dueño del *proceso* de ffmpeg, así que puede arrancarlo, pararlo, reconfigurarlo y detectar que
muere.

**Consecuencia sobre "varios clientes" (G7):** con ffmpeg escribiendo directo, el modo HTTP usa
`-listen 1` → **un solo cliente**. El spec prometía varios. Se elimina la promesa (YAGNI): **un
cliente en todos los modos**, como en v0.2.0.

**Cómo se averigua el cliente conectado sin estar en el camino de datos:**

- **UDP:** la IP de destino configurada + la última IP que se anuncie por udp/8007.
- **TCP/HTTP:** leyendo `/proc/net/tcp` (el `peer` de la conexión `ESTABLISHED` con nuestro puerto
  local). Es una lectura de 30 líneas, sin tocar el tráfico.

---

## G3 — Origen de las métricas: `-progress` de ffmpeg

El daemon **no estima**: lee los números del propio ffmpeg (`frame`, `fps`, `bitrate`,
`dup_frames`, `drop_frames`, `speed`). Es más fiable que contar bytes en un pipe, y de paso da
`dup_frames`/`drop_frames`, que permiten avisar de que la consola no llega a codificar en tiempo
real.

Frecuencia de actualización de `-progress`: ~0,5 s. La UI refresca a 4 Hz, así que el dato puede
ir medio segundo atrasado: aceptable.

---

## G4 — El mapa de botones del mando: **RESUELTO SIN TOCAR LA CONSOLA**

**Suposición del spec (§6.2):** el spec asignaba A/B/START/SELECT/L/R a botones concretos de pygame.
Eso era **una suposición sin base**. Lo que expone el kernel:

```
B: KEY=400000000 1fff000000000000 0 0 c000000000000 2
B: ABS=3003c
```

Traducido: `KEY_G`, un rango de teclas de volumen/power/META (los botones Start/Select), y
`BTN_THUMB`/`BTN_THUMB2`. SDL2 ve **17 botones + 1 hat** pero el orden de índices no se deduce de
ahí.

**La fuente autoritativa:** `/usr/share/emulationstation/es_input.cfg` de la consola, bloque
`deviceName="Anbernic RG40XX-H Controller"`:

```xml
<input name="a"        type="button" id="3"  value="1" code="304" />
<input name="b"        type="button" id="4"  value="1" code="305" />
<input name="down"     type="hat"    id="0"  value="4" />
<input name="hotkey"   type="button" id="11" value="1" code="312" />
<input name="l2"       type="button" id="13" value="1" code="314" />
<input name="l3"       type="button" id="12" value="1" code="313" />
<input name="left"     type="hat"    id="0"  value="8" />
<input name="pagedown" type="button" id="8"  value="1" code="309" />
<input name="pageup"   type="button" id="7"  value="1" code="308" />
<input name="r2"       type="button" id="14" value="1" code="315" />
<input name="r3"       type="button" id="15" value="1" code="316" />
<input name="right"    type="hat"    id="0"  value="2" />
<input name="select"   type="button" id="9"  value="1" code="310" />
<input name="start"    type="button" id="10" value="1" code="311" />
<input name="up"       type="hat"    id="0"  value="1" />
<input name="x"        type="button" id="6"  value="1" code="307" />
<input name="y"        type="button" id="5"  value="1" code="306" />
```

**Por qué el campo `id` es el índice de pygame:** la wiki de Batocera
(`wiki.batocera.org/diagnose_joysticks_issues`, consultado vía context7) define la sintaxis de
`es_input.cfg` así:

> `id` — "the number affected in the **sdl2-jstest** session when the button/axis is manipulated"
> `code` — "the code that the control is 'pressed' on in the **evtest** session"

SDL2 es la misma API que usa pygame, así que `id` **es** el `event.button` que pygame reporta.

**Y las etiquetas físicas:** la wiki de KNULLI (`knulli.org/play/basic-inputs/` y
`knulli.org/configure/controls/`) es explícita:

> "KNULLI names face buttons **not by their label but by their direction**" — X = norte, A = este,
> B = sur, Y = oeste.

El driver del fabricante mapea por etiqueta (por eso el bloque llama `a` al código 304), de modo que
el **índice 3 es el botón impreso como "A"** — el mismo que confirma en ES. La UI debe usar esa
misma tabla para no desincronizar los reflejos del usuario.

**Tabla final (en el spec §6.2):** A=3, B=4, X=6, Y=5, START=10, SELECT=9, Función=11, L1=7,
R1=8, L2=13, R2=14, L3=12, R3=15, cruceta=hat 0 (1/2/4/8).

**Acción:** ninguna captura empírica hace falta. Se añade un flag `swap_ab` en `config.json`
(defecto `false`) como red de seguridad por si otro firmware mapeara A/B al revés. La **verificación
por el usuario** (que A confirme y B salga) queda como paso de pruebas manuales, no de
descubrimiento.

---

## G5 — "El stream sobrevive a un reinicio de la consola": **falso**

El spec (§10) decía que el daemon arranca el encoder al iniciarse, y por tanto el stream
sobrevive a un reinicio de la consola. Pero **el daemon solo arranca cuando se lanza la app desde
el menú** → tras un reinicio de la consola no hay daemon ni stream.

**Corrección:** lo que sí se cumple es:

- el stream sobrevive al **cierre de la UI** ✔ (decisión D2);
- el stream sobrevive a los **reinicios de ES** ✔ (el daemon está en su propia sesión, `setsid`);
- el stream **no** sobrevive a un reinicio de la consola, salvo que se instale el servicio opcional
  de `/etc/init.d` (fuera de alcance en §3).

---

## G6 — `preset` inconsistente

`config.json` incluye `preset` (§6.4) pero las claves de `set` (§6.1) no lo listan. Se añade
`preset` a las claves, con validación contra la escalera de x264 (`ultrafast`, `superfast`,
`veryfast`, `faster`, `fast`, `medium`, `slow`).

---

## G7 — Modo HTTP con varios clientes: **imposible sin el daemon en el camino**

Ver G2. Se unifica el criterio: **un cliente a la vez en los tres modos**, y se documenta.

---

## G8 — Editar la IP de destino desde la UI: **no estaba resuelto**

El spec-era asumía que se podía escribir una IP. En la consola no hay teclado físico, y el teclado
en pantalla pertenece a ES (que no está visible mientras corre nuestra app).

**Opciones:**

| Opción | Coste | Veredicto |
|---|---|---|
| Selector de clientes conocidos (los que se han anunciado) | trivial | **se hace** |
| Editor numérico con D-pad (4 octetos, se ajusta con ←→) | bajo | **se hace** |
| Teclado en pantalla propio en pygame | medio | no hace falta |
| Editar por SSH | cero | se mantiene como respaldo |

**Decisión:** la UI ofrece un **selector de destinos**: la IP actual + las últimas IPs que se han
anunciado (el daemon guarda las 10 últimas). Para una IP nueva, se usa el editor numérico de 4
octetos con el D-pad. Editar por SSH sigue siendo el respaldo.

---

## G9 — Mecanismo nativo de hooks: descubierto, no usado

KNULLI tiene un punto de extensión oficial:

```
/usr/share/knulli/configgen/scripts/ports_hooks.sh   →  do_gamestart <sistema> <juego>
                                                         do_gamestop  <sistema> <juego>
```

El `emulatorlauncher` invoca los hooks en `gameStart`/`gameStop` (junto a `battery_saver_hooks.sh`,
`fb-flush-hook.sh`, `power_led_hooks.sh`…).

El flujo de la app **no lo necesita** (el port ES es la propia app), pero habilita una función
atractiva: **auto-emitir mientras juegas** (hook `gameStart` → arranca el stream, `gameStop` → para).
Queda anotado como **fuera de alcance** de la v0.3.0 y como candidato natural para la v0.4.0.

---

## G10 — Coste de CPU de la UI sobre fb0 → **MEDIDO (2026-11-29)**

**Suposición:** la UI escribe 1,2 MB por frame en fb0, que son 37 MB/s sobre un A53 de 4 núcleos
que ya tiene el encoder ocupando ~1.

**Medición:** `utime+stime` del proceso del panel (el método de `tools/glass_ref.py`), con
EmulationStation parado y el panel lanzado como lo lanza ES (ES tiene que soltar la pantalla: su
API `/launch` responde 200 y no lanza nada).

| Métrica | Medido |
|---|---|
| CPU del panel, stream apagado | 6,7-7,3 % de un núcleo |
| CPU del panel, stream en marcha | 8,2-9,4 % |
| Repintados, stream en marcha | **1,40/s** (mediana del intervalo: 0,435 s) |
| Repintados, stream apagado | **0 en 20 s** |
| Tráfico de píxeles | **1,72 MB/s** (no 37) |
| `write()` a `/dev/fb0` | **0** (strace, 12 s, 12 hilos) |

**Dos hallazgos:**

1. **El mecanismo no era el que se suponía.** El panel **mapea** fb0 y dibuja con EGL/GLES sobre
   la GPU Mali; nunca lo escribe con `write()`. La cifra de bytes (1,2 MB) era correcta, la del
   tráfico no: 21 veces menos.
2. **El coste real estaba en el audio, no en fb0.** `pygame.init()` abría el dispositivo de audio
   (PipeWire) para un panel que no reproduce ningún sonido: con `SDL_AUDIODRIVER=dummy` el panel
   pasa de **6,7 % a 1,7 %** de un núcleo. El sonido del juego lo captura el daemon, no el
   panel.

**Cerrado (2026-11-29):** el arreglo es una línea (`SDL_AUDIODRIVER=dummy` antes de importar
pygame, con un test que lo fija) y el banco ya muestrea el panel (`tools/glass_ref.py` lo cuenta
con el emulador y el encoder). Medido en la consola con el código instalado: **2 % de un núcleo**,
sin ningún descriptor de audio abierto.

**Salvedad del reloj:** el governor `schedutil` baja los núcleos a 480-1008 MHz con carga, así que
las cifras absolutas dependen de si la consola está ocupada (con el juego corriendo, ~2× más).

---

---

## G11 — Typo corregido

"condiciones reales" estaba escrito en caracteres chinos en el §9 del spec. Corregido.

---

## Impacto en el plan de implementación

| Cambio | Dónde |
|---|---|
| El daemon no reenvía datos; ffmpeg escribe directo y el daemon lee `-progress` | §5, §6.1 |
| El cliente conectado se lee de `/proc/net/tcp` + anuncios | §6.1 |
| Un solo cliente en todos los modos | §2, §6.1, §7 |
| Mapa de botones por determinar empíricamente → **resuelto desde `es_input.cfg`** | §6.2 |
| La UI repinta solo cuando cambia | §6.2 (y paso de plan G10) |
| La IP de destino se edita con un editor numérico + selector de clientes | §6.2 (nuevo) |
| Correcciones de G5, G6, G11 | §6.4, §10, §9 |


---

## Verificacion end-to-end de la v0.3.0 (2026-11-28)

| # | Criterio | Resultado |
|---|---|---|
| 1 | La pantalla muestra el panel, no negro | **OK** (captura en `docs/console-ui.png`) |
| 2 | A enciende y muestra la URL de VLC | **OK** (el panel muestra `VLC udp://@:8008` en azul) |
| 3 | Se cambian los campos con la cruceta | **OK** (el campo seleccionado se resalta en verde) |
| 4 | B sale a ES y el stream sigue | **OK** (el daemon sobrevive al `restart` de ES: frames 4942 -> 5303) |
| 5 | El estado en vivo es real | **OK** (bitrate y fps salen del `-progress` del encoder: 3040 kbps, 30,64 fps) |
| 6 | El banco deja el default ganador | **OK** (realtimeoff_gop6: 0,865 s y 0,841 s en dos rondas) |
| 7 | `install.sh` instala y funciona | **OK** (probado sobre la consola: sube, valida, migra la config y arranca el daemon) |
| 8 | Un cliente que entra tarde decodifica | **OK** (0,58-0,83 s con `repeat-headers`) |
| - | Solo un encoder en marcha | **OK** (verificado por el recuento de procesos) |
| - | Un solo daemon | **OK** (bug encontrado y corregido: el lock con PID) |

### Pendiente

**Los botones** (que A confirme, que B salga y que la cruceta mueva) no se pueden verificar sin el
mando en la mano: la tabla de indices sale de `es_input.cfg` y es autoritativa, pero falta la
comprobacion en la consola real. Queda a la espera de que el usuario este delante.

### Bugs reales encontrados durante la verificacion

1. **El daemon no era singleton**: dos instancias se peleaban por el socket y el panel mostraba
   `off` mientras se emitia. Corregido con un lock por PID.
2. **El rojo del framebuffer es `(253,0,0)`**, no `(255,0,0)`: una comparacion exacta del detector
   nunca detectaba el marcador (esto rompia el banco entero).
3. **Sin `repeat-headers` un cliente que entra tarde no decodifica** (bug del producto, no del
   banco).
