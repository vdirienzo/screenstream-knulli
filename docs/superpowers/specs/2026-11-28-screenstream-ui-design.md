# ScreenStream v0.3.0 — UI de consola y minimización de latencia

**Fecha:** 2026-11-28
**Estado:** diseño aprobado por el usuario, pendiente de plan de implementación
**Repositorio:** `vdirienzo/screenstream-knulli` (rama `feature/console-ui`, PR hacia `main`)

---

## 1. Contexto

ScreenStream v0.2.0 funciona: captura `/dev/fb0`, codifica a H.264 y lo reparte por UDP/HTTP/TCP
con ~0,57 s de latencia en UDP. Pero la experiencia de uso en la consola es mala:

- Al lanzar `START → Ports → ScreenStream` la pantalla se queda **en negro** (la "patanalla") y no
  da ninguna información. El launcher escribe el estado en `/dev/tty0`, que **no es visible** en el
  LCD de estos dispositivos (no hay `fbcon` en el dmesg), así que el usuario no se entera de nada.
- No hay forma de **ver** si el stream está activo, a qué IP/puerto apunta, cuál es el bitrate, ni
  si un cliente está conectado.
- No hay forma de **configurar** nada desde la consola: modo, destino, puerto, FPS y GOP hay que
  editarlos por SSH.
- El usuario debe "*hacer clic*" en la app para activarla, y la app debe **avisar** de que ya está
  stremeando y **dónde debe apuntar VLC**.

En paralelo, se quiere **minimizar la latencia**: hoy el encoder usa `-g 12` (un keyframe cada
367 ms), así que tras perder un paquete la imagen se queda corrupta hasta 367 ms.

## 2. Objetivos

1. Una **interfaz gráfica en la propia consola** (640×480, mando) que:
   - muestre el estado real del stream (ON/OFF, modo, destino, puerto, bitrate, fps, cliente);
   - permita configurar los parámetros básicos y de calidad desde el mando;
   - se active con **un botón** y confirme que ya está stremeando y a qué IP/puerto apunta VLC.
2. El **stream sobrevive** al cierre de la interfaz: se sale a ES, se juega, y la TV sigue
   mostrando la consola.
3. **Minimizar la latencia** con un banco de pruebas que mida de verdad (sin artefactos de
   medición) y deje el repo con la configuración ganadora.

## 3. No objetivos (fuera de alcance)

- **Audio.** El stream sigue siendo solo imagen. Meter audio del ALSA de la consola es otro
  proyecto.
- **Control remoto.** Lo que ves en la TV no es interactivo.
- **Varios clientes simultáneos.** Se admite **un solo cliente** en los tres modos (como en v0.2.0).
  Ver el gap analysis G2/G7: ffmpeg escribe directamente al transporte, así que no hay nadie que
  pueda atender a varios.
- **Autostart al encender la consola.** Se deja como script opcional en `/etc/init.d`, no se
  instala por defecto.

## 4. Decisiones tomadas (con el usuario)

| # | Decisión | Motivo |
|---|---|---|
| D1 | UI = **app pygame a pantalla completa** | Verificado: pygame 2.5.2 + SDL2 con driver `mali` renderizan en la consola; el mando llega con 17 botones + hat |
| D2 | El **stream sigue** al salir de la UI | La TV es la segunda pantalla de la consola: hay que poder jugar mientras se emite |
| D3 | Alcance de la UI = **básicos + calidad** | ON/OFF, modo, destino, puerto, FPS, GOP + botón de anunciar cliente. El estado en vivo va siempre |
| D4 | Latencia = **banco de pruebas**, no aplicar `-g 6` a ciegas | Elijamos la variante que mida mejor, no la que suene mejor |
| D5 | El daemon se **reescribe en Python** (`screencastd.py`) y `discover.py` se fusiona dentro | El estado real exige que el daemon sea dueño del transporte |
| D6 | Todo el trabajo entra en el **repo de GitHub con PR** | Que quede versionado y se pueda seguir mejorando |

## 5. Arquitectura

```
 EmulationStation
      │  lanza
      ▼
 /userdata/roms/ports/ScreenStream.sh
      │  1. ¿hay socket?  no → arranca screencastd.py
      │  2. exec ui.py
      ▼
 ┌───────────────────────────────────────────────────────────┐
 │ ui.py  (pygame, 640×480, mando)                          │
 │   - dibuja el panel                                      │
 │   - lee el mando                                         │
 │   - cliente del socket Unix                              │
 └───────────────────────┬───────────────────────────────────┘
                         │ socket Unix /var/run/screenstream.sock
                         │ JSON line-delimited
 ┌───────────────────────▼───────────────────────────────────┐
 │ screencastd.py  (daemon, sobrevive a la UI)              │
 │   - posee el proceso ffmpeg (lo arranca/pará/reconfigura) │
 │   - lee las métricas de ffmpeg vía -progress             │
 │   - socket de control (status/start/stop/set/clientes)   │
 │   - descubrimiento UDP/8007                              │
 │   - persiste config.json                                 │
 └───────────────────────────────────────────────────────────┘
                    │  lanza ffmpeg con -progress
                    ▼
        ffmpeg ──escribe DIRECTO──▶ transporte (udp/http/tcp)
```

### El daemon NO está en el camino de los datos

**Decisión tomada en el gap analysis (G2).** ffmpeg escribe directamente al transporte, igual que
en v0.2.0, y el daemon **no toca los bytes**. Motivos:

- **Latencia.** Si el daemon reenvía el MPEG-TS, el pipe de 64 KB entre ffmpeg y el daemon añade
  hasta ~170 ms de búfer a 3 Mbit/s.
- **Corrupción.** Trocear y reensamblar paquetes TS de 188 bytes es un riesgo innecesario.
- **Simplicidad.**

El daemon sigue siendo el **dueño del proceso** de ffmpeg (lo arranca, lo para, lo reconfigura,
detecta que muere) y obtiene las métricas del propio ffmpeg con `-progress`
(`frame`, `fps`, `bitrate`, `dup_frames`, `drop_frames`, `speed`).

El cliente conectado se averigua **sin tocar el tráfico**: en UDP, la IP de destino y la última
anunciada por udp/8007; en TCP/HTTP, el `peer` de la conexión `ESTABLISHED` en `/proc/net/tcp`.

## 6. Componentes

### 6.1 `screencastd.py` (daemon)

**Responsabilidad:** ser el único dueño del encoder y del transporte, y exponer el control.

**Interfaz externa:** socket Unix en `/var/run/screenstream.sock` (root-only, permisos 0600).
Protocolo JSON delimitado por saltos de línea.

| Petición | Respuesta |
|---|---|
| `{"cmd":"status"}` | objeto `Status` (ver §7) |
| `{"cmd":"start"}` | `{"ok":true}` — arranca el encoder si estaba parado |
| `{"cmd":"stop"}` | `{"ok":true}` — para el encoder (el daemon sigue vivo) |
| `{"cmd":"set","key":"gop","value":6}` | `{"ok":true}` — cambia un parámetro y persiste |
| `{"cmd":"clients"}` | `{"clients":[{"ip":"…","seen":"…"}]}` |
| `{"cmd":"subscribe"}` | la conexión pasa a recibir un evento `{"event":"status","data":{…}}` en cada cambio o cada 500 ms |

**Claves de `set`:** `mode` (`udp`/`http`/`tcp`), `target` (IP), `port` (int), `fps` (int),
`gop` (int), `preset` (escalera de x264: `ultrafast`, `superfast`, `veryfast`, `faster`, `fast`,
`medium`, `slow`).
Cada `set` reescribe `config.json` de forma atómica (`tmp` + `os.replace`) y reinicia el encoder
si el cambio afecta al flujo (modo, destino, puerto, fps, gop, preset) — un keyframe extra y listo.

**Gestión del encoder:**

1. ffmpeg se lanza con el transporte como salida directa y `-progress <fichero>` para las métricas.
2. El daemon **lee ese fichero de progreso** (`frame`, `fps`, `bitrate`, `dup_frames`,
   `drop_frames`) → las métricas son las del propio ffmpeg, no estimaciones.
3. Si ffmpeg muere: relanzar con backoff **1s → 2s → 4s → 8s → tope 30s**, publicar `last_error`.
4. Si el puerto está ocupado: `last_error = "puerto ocupado"` y **no** reintentar en bucle cerrada
   (fallo explícito, no el silencio que encontramos en v0.2.0).
5. `SIGTERM`/`SIGINT` → parar ffmpeg y salir limpiamente.

**Transportes** (ffmpeg escribe directo; el daemon solo configura y vigila):

| Modo | Transporte | Cliente(s) |
|---|---|---|
| `udp` | `udp://<target>:<puerto>` con `pkt_size=1316` | 1 (unicast) |
| `http` | `-listen 1` + `-f mpegts http://0.0.0.0:<puerto>/stream.ts` | 1 |
| `tcp` | `-listen 1` + `-f h264 tcp://0.0.0.0:<puerto>` | 1 |

**Cliente conectado:** se lee de `/proc/net/tcp` (el `peer` de la conexión `ESTABLISHED` con
nuestro puerto local) y, en UDP, de la última IP anunciada por udp/8007.

**Descubrimiento (fusionado desde `discover.py`):** el daemon abre un socket UDP en `8007`; cada
datagrama recibido cambia `target` a la IP de origen y reinicia el encoder. Se guarda un
histórico de las últimas 10 IPs que se han anunciado, para el selector de destinos de la UI.

### 6.2 `ui.py` (interfaz)

**Responsabilidad:** mostrar el estado, recoger la entrada y pedir cambios por el socket.

**Renderizado:** pygame con `SDL_VIDEODRIVER` por defecto (el driver `mali` ya funciona, verificado),
`SDL_NOMOUSE=1`, ventana 640×480. Fuentes DejaVu (`/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf`).

**La UI repinta solo cuando algo cambia** (un `set`, un evento del daemon, una pulsación), no a
30 fps fijos: escribir 1,2 MB por frame en `fb0` son 37 MB/s de memcpy sobre un A53 que ya tiene el
encoder ocupando un núcleo (gap analysis G10). El estado llega por `subscribe` a ~2 Hz.

**Distribución de la pantalla (640×480):**

```
┌──────────────────────────────────────────────────────────┐
│ SCREENSTREAM                          ● STREAMING ON     │
│                                                          │
│  ┌────────────────────┐   MODO      udp                 │
│  │                    │   DESTINO   192.168.100.215      │
│  │    STREAMING       │   PUERTO    8008                │
│  │    ▶ ON            │   ──────────────────────────     │
│  │                    │   VLC  udp://@:8008              │
│  └────────────────────┘   BITRATE   3058 kbps           │
│                            FPS       30                  │
│  ◄ MODO ► ◄ DESTINO ►      CLIENTE  192.168.100.215      │
└──────────────────────────────────────────────────────────┘
 A on/off   B salir   START anunciar   ←→ campo   ↑↓ valor
```

**Mapa de entradas** — ✅ **DEFINITIVO**, obtenido de
`/usr/share/emulationstation/es_input.cfg` de la consola, bloque
`deviceName="Anbernic RG40XX-H Controller"`. Según la wiki de Batocera, el campo `id` de ese
fichero **es el índice de botón en SDL2**, que es exactamente lo que reporta pygame
(`event.button`). Los nombres virtuales (`a`, `b`, `pageup`…) son los "Retropad" de Batocera.

| Botón físico | Índice pygame | evtest | Retropad | Acción en la UI |
|---|---|---|---|---|
| **A** (este) | **3** | 304 | `a` | **encender / apagar el stream** (confirmar) |
| **B** (sur) | **4** | 305 | `b` | **salir a ES** (el daemon sigue) |
| **X** (norte) | 6 | 307 | `x` | acción secundaria (abrir el editor de destino) |
| **Y** (oeste) | 5 | 306 | `y` | alternar el panel de diagnóstico |
| **START** | 10 | 311 | `start` | ayuda: cómo anunciar el cliente |
| **SELECT** | 9 | 310 | `select` | alternar el panel de diagnóstico |
| **Función (F)** | 11 | 312 | `hotkey` | mostrar atajos |
| **L1 / R1** | 7 / 8 | 308 / 309 | `pageup`/`pagedown` | valor − / + |
| **L2 / R2** | 13 / 14 | 314 / 315 | `l2`/`r2` | valor − / + |
| **Cruceta** | hat 0 | 1/2/4/8 | `up`/`right`/`down`/`left` | navegar / cambiar valor |

Notes:

- KNULLI nombra los botones de cara **por dirección**, no por etiqueta impresa ("Face buttons are
  indicated by direction"). El driver del fabricante mapea por etiqueta, así que el índice 3 es el
  botón **impreso como "A"**, que es el mismo que confirma en ES.
- La cruceta llega como **hat** (`event.type == JOYHATMOTION`, `event.hat == 0`), con los valores
  1=arriba, 2=derecha, 4=abajo, 8=izquierda.
- Se añade un flag `swap_ab` en `config.json` (por defecto `false`) por si en algún firmware el
  driver mapeara A/B al revés: el usuario lo cambia sin tocar código.

**Editor de la IP de destino** (gap analysis G8): no hay teclado físico, y el teclado en pantalla
pertenece a ES (que no está visible mientras corre la app). La UI lo resuelve con dos mecanismos:

1. **Selector de destinos**: la IP actual + las últimas 10 IPs que se han anunciado por udp/8007
   (el daemon las guarda). Se elige con ↑↓.
2. **Editor numérico de 4 octetos**: con ←→ se elige el octeto y con ↑↓ se ajusta su valor
   (0-255). Confirmar con A, cancelar con B.

Editar por SSH sigue siendo el respaldo y no se elimina.

**Flujo de usuario:**

1. `START → Ports → ScreenStream` → ES se cierra y la app ocupa la pantalla.
2. La app muestra el estado real (leído del daemon) y la URL de VLC.
3. El usuario **pulsa A** → el daemon arranca el encoder → la app pasa a `● STREAMING ON` en verde y
   muestra la URL a la que debe apuntar VLC.
4. Si el cliente se anuncia (udp/8007), la app actualiza la fila `CLIENTE` y la URL en vivo.
5. **B** → la app sale, ES vuelve, **el stream sigue**. Al reabrir la app dice que ya está
   stremeando.

**Colores:** fondo `#12161C`, texto `#F2F4F7`, acentos `#9AA4B2`, ON `#4ADE80`, OFF `#6B7280`,
error `#F87171`.

### 6.3 `ScreenStream.sh` (launcher de ES)

```sh
#!/bin/bash
# asegura el daemon y arranca la UI
[ -S /var/run/screenstream.sock ] || setsid nohup python3 /userdata/screenstream/screencastd.py &
sleep 1
exec python3 /userdata/screenstream/ui.py
```

`exec` para que ES recupere el control al salir de la app.

### 6.4 `config.json`

Fuente única de verdad (sustituye a `modo`, `target` y `puerto` sueltos de v0.2.0):

```json
{
  "version": 1,
  "mode": "udp",
  "target": "192.168.100.215",
  "port": 8008,
  "fps": 30,
  "gop": 6,
  "preset": "ultrafast",
  "swap_ab": false
}
```

`swap_ab` intercambia los botones de confirmar y salir (red de seguridad por si otro firmware
mapea A/B al revés).

## 7. Modelo de datos

```json
{
  "state": "on",              // on | off | error
  "mode": "udp",
  "target": "192.168.100.215",
  "port": 8008,
  "fps": 30,
  "gop": 6,
  "preset": "ultrafast",
  "bitrate_kbps": 3058,
  "fps_measured": 30.0,
  "frame": 12345,
  "dup_frames": 0,
  "drop_frames": 0,
  "client": "192.168.100.215",
  "uptime_s": 312,
  "encoder_restarts": 0,
  "last_error": null
}
```

## 8. Manejo de errores

| Situación | Comportamiento |
|---|---|
| ffmpeg muere | relanzar con backoff; `last_error` con el stderr; la UI lo muestra en rojo |
| puerto ocupado | error explícito, sin reintentos agresivos; la UI dice "puerto ocupado" |
| el daemon no está vivo | la UI lo detecta (no hay socket) y ofrece "arrancar el daemon" |
| la config está corrupta | el daemon la ignora, usa los defaults y lo reporta |
| cambio de parámetro con el stream activo | reinicio del encoder (1 keyframe) y actualización del estado |
| el cliente UDP no se anuncia | se muestra "—" en CLIENTE y se sugiere START (ayuda) |

## 9. Tarea 2: banco de pruebas de latencia

`tools/latency-bench.sh` — método del marcador de color (a prueba de artefactos: no depende de los
timestamps del contenedor ni del búfer del demuxer de ffmpeg):

1. El daemon arranca un encoder **instrumentado** que quema la hora de la consola en la imagen.
2. Se para ES, se pinta un frame ROJO puro en `/dev/fb0` y se anota `T0` (reloj de la consola).
3. El cliente graba el stream y detecta el primer frame rojo; su `mtime` es la llegada.
4. `latencia = mtime − T0 − desfase_de_reloj`.

Desfase de reloj estimado con el RTT/2 de un ping (ambos relojes por NTP).

**Variantes a medir** (con el stream real, no sintético):

| Eje | Valores |
|---|---|
| filtro `realtime` | con / sin él — quitarlo puede ahorrar 1 frame (33 ms) si el pacing propio de `fbdev` basta |
| `gop` | 4 / 6 / 12 — recuperación tras paquete perdido: 133 / 167 / 367 ms |
| `preset` | ultrafast / superfast — superfast dio **menos** bitrate (2384 vs 3058 kbps) en la medición preliminar, hay que confirmarlo en condiciones reales |
| `fps` | 30 / 24 / 20 — menos bitrate y más CPU libre para el emulador |

**Salida:** tabla con bitrate, fps, latencia y recuperación; y **el repo se queda con la variante
ganadora como default** en `config.json` y en `stream.sh`. Los parámetros siguen siendo ajustables
desde la UI.

## 10. Migración desde v0.2.0

- `screencastd.py` sustituye a `stream.sh` + `discover.py`.
- `config.json` sustituye a `modo` / `target` / `puerto`: el instalador **migra** los ficheros
  sueltos al JSON la primera vez.
- `ScreenStream.sh` pasa a ser el launcher de la UI (antes era el toggle).
- La UI incluye un "toggle" del stream → se mantiene la capacidad de encender/apagar sin salir de
  la UI.

**Sobre la supervivencia del stream:**

| Evento | ¿El stream sigue? |
|---|---|
| Cerrar la UI (B) | **sí** (decisión D2: el daemon vive en su propia sesión) |
| Reiniciar EmulationStation | **sí** |
| Reiniciar la consola | **no**, salvo que se instale el servicio opcional de `/etc/init.d` (§3, fuera de alcance) |

## 11. Pruebas

**Unitarias** (pytest, sin hardware y **sin pygame** — se ejecutan en el PC de desarrollo):
carga/validación/escritura atómica de `config.json` (incluida la config corrupta); parseo del
fichero `-progress` de ffmpeg (`frame`, `fps`, `bitrate`, `dup_frames`, `drop_frames`); búsqueda del
peer de un puerto en `/proc/net/tcp`; protocolo del socket (`parse_request` / `format_response` y
el comando `build_command`); layout de la UI (que la URL de VLC y el estado aparecen en la vista);
mapa de entradas (que A confirma y B sale, y que `swap_ab` los intercambia).

**De integración** (en la consola): arrancar el daemon, `status` por socket, `set`, `start`,
`stop`, cliente TCP que lee y valida el MPEG-TS, descubrimiento UDP/8007, respuesta a la muerte
de ffmpeg, y que no queden dos encoders.

**De hardware** (manuales): arrancar la UI y navegar con el mando; comprobar que el stream sigue
vivo al salir de la UI; medir la latencia con el banco de pruebas en la red real.

## 12. Riesgos

| Riesgo | Mitigación |
|---|---|
| ES vuelve a arrancar mientras la UI sigue viva | La UI hace `exit()` explícito al pulsar B; `exec` en el launcher. **Descartado por medición**: ES no repinta mientras la app corre (gap analysis G1) |
| El daemon y la UI compiten por la CPU | La UI repinta solo cuando algo cambia; el daemon lee `-progress` en vez de parsear el stream |
| ffmpeg monopoliza la CPU | El daemon reporta `dup_frames`/`drop_frames`; el usuario puede bajar FPS y GOP desde la UI |
| El índice de cada botón del mando no es el esperado | La tabla viene de `es_input.cfg` (misma API que pygame) + la wiki de KNULLI; además hay un flag `swap_ab` |
| La UI se queda colgada y ES no vuelve | El daemon detecta el cierre del socket del cliente y puede relanzar la UI; timeout en el launcher |
| El cliente UDP nunca se anuncia | El modo HTTP está siempre disponible (el cliente inicia) y la UI muestra la ayuda de anuncio |
| La IP que hay que escribir no se puede teclear | Selector de destinos + editor numérico de 4 octetos (gap analysis G8) |

## 13. Criterios de aceptación

1. `START → Ports → ScreenStream` muestra una pantalla con el estado y los parámetros, no una
   pantalla negra.
2. Con un dedo en **A** el stream se enciende y la UI confirma `● STREAMING ON` con la URL de VLC
   (IP y puerto) a la vista.
3. Se pueden cambiar modo, destino, puerto, FPS y GOP con el mando, y el cambio se aplica al
   encoder sin reiniciar la app.
4. Al pulsar **B** la UI sale, ES vuelve, y **el stream sigue activo** (verificable con un cliente
   VLC conectado).
5. El estado en vivo (bitrate, fps, cliente) refleja la realidad, no valores estimados: salen de
   `-progress` del propio ffmpeg.
6. `tools/latency-bench.sh` produce una tabla comparativa y el default del repo es la variante
   ganadora.
7. `install.sh` instala la v0.3.0 en una consola limpia y el flujo completo funciona.
8. El mapa de botones está **medido**, no supuesto: la tabla de la UI sale de una captura real de
   eventos.

## 14. Fuera de alcance

Audio, control remoto, varios clientes, autostart por defecto, auto-emitir al jugar (hook
`ports_hooks.sh`, gap analysis G9), y soporte para dispositivos que no sean Allwinner H700 (el
diseño es genérico, pero la UI asume 640×480 y mando).
