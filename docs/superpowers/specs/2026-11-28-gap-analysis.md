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
| G4 | "El mapa de botones del mando" | **No deducible** | paso de plan: captura empírica |
| G5 | "El stream sobrevive a un reinicio de la consola" | **Falso** | corregir el spec |
| G6 | `preset` en `config.json` pero no en las claves de `set` | Inconsistencia | corregir |
| G7 | HTTP con varios clientes | **No es posible** sin el daemon en el camino | 1 cliente siempre |
| G8 | "Editar la IP de destino desde la UI" | **No resuelto** | editor numérico con D-pad |
| G9 | Mecanismo nativo de hooks (`ports_hooks.sh`) | **Descubierto, no usado** | fuera de alcance, anotado |
| G10 | Coste de CPU de la UI sobre fb0 | **Sin medir** | paso de plan: medir y limitar el repintado |
| G11 | Typo "condiciones reales" en chino | Cosmético | corregido |

---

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

## G4 — El mapa de botones del mando: **no se puede deducir**

El spec (§6.2) asignaba A/B/START/SELECT/L/R a botones concretos de pygame. Eso es **una suposición
sin base**. Lo que expone el kernel:

```
B: KEY=400000000 1fff000000000000 0 0 c000000000000 2
B: ABS=3003c
```

Traducido: `KEY_G`, un rango de teclas de volumen/power/META (RIGHTMETA/LEFTMETA = los botones
Start/Select), `BTN_THUMB`/`BTN_THUMB2`, y 4 ejes ABS + hat. SDL2 ve **17 botones + 1 hat** pero
el orden de indices no se deduce de aquí.

**Acción:** paso obligatorio del plan — **captura empírica**: un script registra los eventos de
pygame durante 60 s mientras el usuario pulsa cada botón del mando; de ahí sale el mapa
`botón físico → índice de pygame` que va en la tabla del spec. Hasta entonces, la tabla del spec
lleva una marca de "por confirmar".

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

## G10 — Coste de CPU de la UI: sin medir

La UI escribe 1,2 MB por frame en `fb0`. A 30 fps son 37 MB/s de memcpy, sobre un A53 de 4 núcleos
que ya tiene el encoder ocupando ~1.

**Acción (paso de plan):** medir el consumo de la UI con el encoder activo. Si molesta, la UI
**repinta solo cuando el estado cambia** (no a 30 fps fijos), lo que además encaja con el diseño
de "refrescar a 4 Hz el estado". La UI debe ser *reactiva*: redibuja al cambiar un valor o al
llegar un estado nuevo, no en bucle.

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
| Mapa de botones por determinar empíricamente | §6.2 (y paso de plan) |
| La UI repinta solo cuando cambia | §6.2 (y paso de plan G10) |
| La IP de destino se edita con un editor numérico + selector de clientes | §6.2 (nuevo) |
| Correcciones de G5, G6, G11 | §6.4, §10, §9 |
