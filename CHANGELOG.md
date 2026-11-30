# Changelog

## Sin publicar

### El tema del sonido, cerrado (medido, no supuesto)

- **El retraso con sonido lo pone el reproductor, no la consola.** Medido el 2026-11-29 sobre el
  mismo stream y el mismo segundo: los paquetes de vídeo llegan al PC con `llegada − marca = 0 ±
  9 ms`, y el sonido y la imagen dentro del MPEG-TS están a **10-20 ms**. Lo que cuesta el
  retraso es que el reproductor retenga la imagen hasta que el sonido la alcance:

  | mpv, UDP con sonido | Retraso de la imagen |
  |---|---|
  | `--no-audio --untimed` | 0,200 s |
  | por defecto (`--video-sync=audio`) | **1,364 s** |
  | `--video-sync=desync` | **0,210 s** |
  | `--untimed` a secas | 1,597 s (no arregla nada) |

- **La guía del panel y `tools/watch.sh --audio` ahora usan `--video-sync=desync`**: el sonido
  conserva su reloj y la imagen no lo espera. Es lo que hacen Moonlight y Sunshine. Antes se
  quitaba `--untimed`, que no arregla nada (1,597 s).
- **Dos modos no son fiables con sonido** (medido): en **HTTP** el sonido y la imagen no se
  mantienen sincronizados (el reproductor ve el sonido a 7,5 s de la imagen) y en **RTP** el
  sonido va en otra sesión con su propio reloj (la imagen llegó 8,8 s tarde una vez de siete).
  **Usa UDP con sonido**; el texto del panel lo dice.
- **El muxador espera menos al sonido**: `-max_interleave_delta` pasa de 100 ms a 40 ms (basta
  para el audio de un fotograma: un paquete Opus son 20 ms). No arregla el retraso (el muxador no
  era la causa) pero la imagen deja de poder esperar 100 ms.
- **El input de audio pierde los bloques del sondeo**, como el de la imagen (`-fflags +nobuffer`):
  sin eso, en HTTP llegaban varios PES con la misma marca y saltos de segundos.
- **La latencia del monitor no es 0,4 s**: PipeWire informa `Latency: 0 usec` y el input de pulse
  no resta nada; la latencia real de la fuente son **43-50 ms** (medida con un tono y el reloj de
  pared). Y `-isync 0` (que ya usábamos) es lo que alinea las dos pistas: sin él, en un fichero
  el vídeo se queda **366 ms** detrás del audio; con él, a **25 ms**. Ahora hay un test que lo
  fija.

### El panel, la CI y el reloj de la consola

- **El panel no abre el mixer de audio que no usa**: `pygame.init()` abría el dispositivo de
  audio (PipeWire) para un panel que no reproduce ningún sonido, y eso costaba ~5 % de un núcleo
  (medido en la consola: 6,7-9,4 % con el dispositivo abierto, **2 %** sin él). El sonido del
  juego lo captura el daemon, no el panel.
- **El panel entra en el banco**: `tools/glass_ref.py` lo muestrea junto al emulador y al
  encoder. El gap analysis (G10, «coste de CPU de la UI sobre fb0, sin medir») queda cerrado: el
  diseño reactivo funciona (**1,4 repintados/s** con el stream en marcha, 0 apagado, 1,72 MB/s de
  píxeles) y el panel **no escribe** en fb0: lo mapea y dibuja con la GPU (el comentario del
  código describía un mecanismo que en esta consola no ocurre).
- **CI**: los 428 tests se ejecutan en cada push, con ruff y con la fuente real de la consola. Lo
  importante: **sin la fuente, 7 tests se saltaban en silencio** y la suite quedaba en verde sin
  haber medido nada («Streaming» a 24 px mide 124 px de verdad y la estimación dice 143: un 13 %
  optimista). Ahora un skip es un fallo.
- **El test de layout mira 2 px menos de lo que hay** (modelaba la altura del texto como
  `int(size*1.15)` = 20 px, y pygame pinta ascender + descender = 22 px) y nunca comparaba el
  texto contra las bandas de foco: una banda que tapaba las colas de las `g`, `p`, `y` pasaba en
  verde. Ahora usa la altura real de la fuente y comprueba que ningún texto queda a medias bajo
  una banda (comprobado que muerde: con el layout roto, los tests antiguos pasaban y este falla
  en los siete idiomas).
- **La conversión de color no tiene arreglo dentro de ffmpeg** (spike medido): swscale no tiene
  conversor «unscaled» para BGRA→YUV420p, el demuxer `fbdev` solo ofrece `-framerate`, y el
  escalador del H700 (G2D) no está expuesto en este kernel. Todas las variantes (`-sws_flags`,
  `scale` al mismo tamaño, `-pix_fmt`) mueven el coste menos de 0,04 núcleos: ruido. `nv12` es
  **peor** (+0,17). La línea se queda como estaba.
- **El reloj de la consola baja a 480-1008 MHz con carga** (governor `schedutil`): las cifras
  absolutas de CPU del CHANGELOG se midieron con la consola ocupada, que es más o menos el doble
  que con la consola descargada. Las proporciones no cambian. Ahora está dicho en los dos README.

### El idioma, en el menú principal

- **El idioma sale de *Configuración* y entra en el menú principal**, entre *Configuración* y
  *Cómo verlo*. Cambiarlo era un viaje de cinco pasos (*START* → cuatro veces ↓ → *A* → elegir →
  *A*); ahora son dos: *A* sobre la fila *Idioma* y *A* sobre el idioma.
- La fila **enseña el idioma en uso** a la derecha, como las demás: `Automatic (Español)` cuando
  sigue al de la consola, o el nombre del idioma elegido (`Français`). Con siete idiomas, se ve de
  un vistazo en cuál está el panel sin abrir la lista.
- El inicio sigue con **cinco filas**: caben porque la caja de la URL es 6 px más baja (192..240)
  y el paso de las filas baja de 34 a 29 px, con la banda de foco a 32 px. Verificado con la
  fuente real de la consola en los siete idiomas: ningún texto se corta, ni se sale de su banda,
  ni pisa al de al lado (holgura mínima: 2 px).
- Los catálogos **no cambian**: los textos `Language` y `Automatic ({name})` ya estaban
  traducidos; sólo cambia dónde se usan.

### Sonido, guías por aplicación y tres idiomas más

- **Audio, experimental** (*Configuración → Audio*, apagado por defecto): el sonido del juego, grabado del monitor
  de la salida por defecto de PipeWire (parlante o HDMI, la que esté en uso) y enviado en Opus
  (96 kbps, 20 ms, `lowdelay`). En UDP y HTTP va en el mismo MPEG-TS; en RTP, en una segunda sesión
  dos puertos más arriba, descrita en el mismo `stream.sdp`. TCP no lleva sonido (H.264 crudo) y el
  panel lo explica. `audio` en `config.json`; cambiarlo reinicia el stream.
- **El sonido no frena la imagen**: ffmpeg pone en cero cada entrada por separado y PipeWire
  arranca un instante después que la pantalla, así que ffmpeg 7 retenía la imagen para esperar al
  sonido (con Aliens: 0,85 s y 1,7 fps; con la pantalla estática, ~100 frames duplicados en 8 s).
  `-isync 0` alinea el sonido con la pantalla (los dos usan el reloj del sistema): 0 duplicados.
  Fragmentos de 20 ms (`-fragment_size`), estampados con la hora de lectura; Opus en CBR y un
  paquete por PES (en silencio el muxer del TS juntaba paquetes hasta 100 ms).
- **Lo que sigue abierto con sonido**: con un juego corriendo, todo reproductor que sincroniza
  imagen y sonido retrasa la imagen (ffmpeg: 0,37-0,49 s en UDP, 0,19 s en RTP; sin sonido,
  0,06 s) y VLC no pudo mostrarla con ninguna caché, ni por UDP ni por RTP, ni con Opus, AAC o
  MP2. Por eso es experimental; el panel lo dice. El diseño robusto es el de Moonlight: el sonido en
  su propio stream, sin sincronizar la imagen con él.
- **Cómo verlo, una guía por aplicación**: *mpv en una PC*, *VLC en una PC*, *Una TV o un celular*
  y *Si no llega nada*, cada una con el comando o el enlace exacto para el modo y el sonido
  actuales (mpv sin `--untimed` si hay sonido; la caché de VLC según el modo; los puertos del
  firewall en RTP). El inicio dice «Abrir en mpv o VLC».
- **Italiano, alemán y ruso** (gettext, como los demás): siete idiomas. Los tests dibujan cada
  pantalla en cada idioma con la fuente de la consola y exigen que nada se corte ni se pise.
- `tools/watch.sh --audio`: mpv sin `--untimed` y el SDP de RTP con la sesión de Opus.
- `tools/preview.py` con las pantallas nuevas; capturas del README regeneradas (inicio,
  configuración y una guía).

### Afinado con un juego real (Aliens en MAME, `tools/glass.py --juego`, 2026-11-29)

- **`glass.py --juego`**: mide con un juego de verdad en vez de un video o una imagen. La consola
  guarda una miniatura de 64x48 de cada frame con su hora (`tools/glass_ref.py`) y en el PC se
  empareja el frame que muestra el reproductor; también muestrea el CPU (consola, emulador, encoder).
  `--encoders` compara variantes del comando del daemon alternándolas, para que el contenido del
  juego no sesgue la comparación.
- **Sin el filtro `fps`**: retenía un frame (solo suelta uno cuando llega el siguiente). `-r` sigue
  dando el ritmo constante. VLC: 0,241 → 0,204 s (3 rondas alternadas).
- **Refresco intra periódico + VBV** (`-intra-refresh 1 -maxrate 6M -bufsize 300k`) en vez de un
  cuadro clave cada 6 frames: todos los frames pesan parecido, sin la ráfaga del cuadro clave.
  La misma latencia en VLC y ningún frame perdido en ninguna ronda (sin él, 2 y 7 en dos de
  ellas); jitter de llegada 49 → 34 ms (mediana de 3 rondas, ruidoso). El GOP pasa a ser el período del refresco:
  **15 por defecto** (con refresco, 6 dio picos de 0,4-0,5 s en VLC y frames perdidos).
- **`config.json` versión 2**: una config de la versión 1 con los perfiles de antes (30/6, 24/6) pasa
  sola a los nuevos (30/15, 24/12); un GOP elegido a mano se respeta. Perfiles: Fluido 30/15,
  Equilibrado 24/12, Ligero 20/10 (medio segundo de refresco en todos).
- **VLC afinado** (`tools/watch.sh`): `--clock-jitter=0` (si no, cada vez que el reloj llega tarde
  agranda el búfer, y nunca lo achica) y `--avcodec-threads=1` (decodificaba con 6 hilos por frames,
  que retienen frames). UDP/RTP con 60 ms y sin descartar ni apurar frames tardíos; HTTP con 100 ms.
  UDP 0,316 → 0,222 s, HTTP 0,230 → 0,201 s y sin frames perdidos.
- **Descartado tras medirlo**: `-muxdelay 0.05 -pcr_period 20` (VLC baja a 12 fps) y `-threads 3`
  (no ahorra CPU).
- Con el juego, la consola va al 260-290 % de 400: emulador ~85 %, encoder 115-135 %.
- El daemon ya no toma una captura de pantalla a un pipe (la referencia del medidor) por otro encoder:
  solo cuenta un ffmpeg que lee `fbdev` y emite por red.

### Latencia en la pantalla del PC (medida con `tools/glass.py`, 2026-11-29)

- **`tools/glass.py`** + **`tools/glass_painter.py`**: la consola pinta su reloj como código de
  barras, la app real lo emite y a cada reproductor (con su ventana) se le pide una captura del
  frame que muestra. La consola entrega un frame decodificado en 0,17-0,19 s; los ~1-2 s que se
  ven son el búfer del reproductor (VLC y mpv tal cual: ~1 s). Con los flags de baja latencia:
  mpv 0,15-0,18 s, VLC `--network-caching=100` 0,30-0,46 s.
- **UDP con `-muxdelay 0.2`**: con 0 el reloj del MPEG-TS salía en el mismo instante que cada frame
  y VLC con búfer corto congelaba la imagen (latencia creciendo 1 s por segundo). HTTP sigue en 0
  (estable así, y 0,2 solo suma).
- **El supervisor ya no espera 30 s para reconectar**: el backoff mezclaba posición y valor
  (1, 4, 30, 30... s y nunca bajaba); ahora 1, 2, 4, 8, 30 s y vuelve a empezar tras una tanda
  estable. Además, un solo supervisor por encoder (antes podían quedar dos vigilando el mismo).

### Latencia (medida con el banco nuevo, 2026-11-29)

- **Las marcas de tiempo salen del reloj de captura** (`-use_wallclock_as_timestamps`, sin
  `setpts=N/fps`). En HTTP/TCP la captura se ponía al día al doble de velocidad tras esperar al
  reproductor, y VLC heredaba la espera como retraso (más de 30 s). `+initial_discontinuity` hace
  que el reproductor resincronice cuando un cambio de ajuste reinicia el encoder.
- **El retraso de HTTP/TCP, medido**: con un receptor que va al ritmo de las marcas de tiempo y que
  se conecta 4 s tarde, 3,741 s con el pipeline antiguo y 0,611 s con el nuevo.
- **Modo RTP + SDP**: H.264 crudo por RTP; `stream.sdp` en la carpeta compartida. Con mpv, 0,116 s
  (lo más rápido medido; ~30 ms menos que MPEG-TS). Banco con pantalla estática: es el mejor caso.
- **`tools/watch.sh`**: abre mpv, ffplay o VLC con sus flags de baja latencia.
- **`tools/bench.py`**: banco de latencia v2. Mide el comando del propio daemon, para ES una sola
  vez, N rondas por variante, y prueba receptores, power save, prioridad bajo carga y perfiles.
- `wifi_powersave_off` y `encoder_nice` en `config.json`, **desactivados por defecto** porque el
  banco no midió mejora suficiente: el power save no cambia la latencia en UDP (en HTTP ahorra
  ~22 ms), y subir la prioridad del encoder no la mejoró bajo carga.
- README: hardware real, arquitectura, latencias por receptor, perfiles y ajustes del sistema.

### Añadido

- **Menús de configuración al estilo de consola**: lista vertical con el valor de cada opción, una
  línea que explica la opción enfocada y la leyenda de botones abajo. Nada cambia hasta confirmar
  con A; B siempre vuelve atrás sin tocar nada.
- **Lenguaje llano + Avanzado**: Conexión, Destino (equipos anunciados o IP a mano), Calidad
  (*Fluida* 30 fps / *Equilibrada* 24 / *Liviana* 20, sacados del banco de latencia) e Idioma; el
  puerto (editor cifra a cifra), los fps y los cuadros clave quedan en *Avanzado*, con
  *Restablecer valores recomendados*.
- **i18n con gettext**: inglés (por defecto), español latinoamericano, portugués de Brasil y
  francés. Sigue el idioma de KNULLI (`knulli.conf`: ES no le pasa `LANG` al panel) y se puede
  forzar desde el panel (`language` en `config.json`). Separador decimal según CLDR, tipografía
  francesa (espacio de no separación antes de `:` y `?`).
- `tools/po2mo.py` compila los catálogos con la librería estándar (no hace falta GNU gettext para
  instalar); `tools/i18n-update.sh` regenera la plantilla con `xgettext`/`msgmerge`;
  `tools/preview.py` dibuja las pantallas de cada idioma en PNG.
- El daemon acepta `{"cmd":"set","values":{...}}`: varias claves de una vez y **un solo**
  reinicio del encoder. Solo reinicia si cambia de verdad algo del flujo (elegir el valor que ya
  había, o el idioma, no corta la TV). `status` añade `language` y `error_code`, que el panel
  traduce.

### Corregido

- **El mando no respondía**: `pygame.joystick.Joystick(i).init()` sin guardar el objeto lo
  destruía al acabar la línea, y pygame 2 cierra el mando al destruirlo (medido: el proceso no
  tenía `/dev/input/event1` abierto). Ahora `inputmap.Mandos` guarda los mandos abiertos. Además,
  en pygame 2 el evento de botón no trae `value` y la cruceta llega como tupla `(x, y)`.
- El puerto ya no cambia con solo tocar la cruceta (pasó de 8008 a 8006 sin querer).
- `install.sh` crea `/userdata/screenstream` antes de subir los ficheros (en una consola nueva la
  copia fallaba sin avisar).

## 0.3.0 — 2026-11-28

### Añadido

- **`screencastd.py`**: daemon que es dueño del encoder. Arranca ffmpeg, lo vigila (lo relanza
  con backoff 1→2→4→8→30 s si muere), expone un **socket Unix de control** con protocolo JSON
  (`status`, `start`, `stop`, `set`, `clients`, `subscribe`) y gestiona el descubrimiento de
  clientes por `udp/8007`.
- El daemon **no está en el camino de los datos**: ffmpeg escribe directo al transporte. Así no se
  añade búfer (el pipe de 64 KB serían ~170 ms) ni se corre riesgo de corromper el MPEG-TS al
  reensamblar paquetes TS.
- Las métricas del panel salen del `-progress` del propio ffmpeg (`frame`, `fps`, `bitrate`,
  `dup_frames`, `drop_frames`), no de estimaciones.
- El cliente conectado se averigua en `/proc/net/tcp` (o es la última IP anunciada, en modo UDP).
- `sscfg.py`: `config.json` con carga tolerante a fallos, validación por rangos y escritura
  atómica. Si el fichero está corrupto, la consola se queda sin stream pero explica por qué.
- **`ui.py`**: la interfaz de la consola, a pantalla completa y con el mando. Muestra el estado
  real (ON/OFF/ERROR), el modo, el destino, el puerto, el bitrate y los fps de verdad, el cliente
  conectado y **la URL exacta que hay que abrir en el reproductor de la TV**. Se enciende y apaga
  con A, se sale con B (el stream sigue), START abre la ayuda y SELECT el diagnóstico. Los campos
  (modo, destino, puerto, FPS, GOP) se cambian con la cruceta.
- `layout.py` e `inputmap.py`: lógica pura, sin pygame, para poder testearla en un PC normal.
- `install.sh` instala la v0.3.0, migra la configuración suelta de la v0.2.0 a `config.json` y
  retira los ficheros que el daemon sustituye.

### Corregido

Bugs de ciclo de vida (los tres tenian la misma causa: al daemon le faltaba un "estado deseado"):

- **Un cambio de parametro encendia un stream apagado.** Ahora hay una bandera `_wanted`: si el
  stream esta apagado, cambiar el FPS o el GOP **no** lo enciende.
- **El backoff del supervisor pisaba un stop del usuario**: si ffmpeg moria solo y el usuario
  paraba el stream durante la espera, el encoder volvia solo. Ahora la espera es interrumpible y
  respeta la intencion del usuario.
- **Apagar el daemon podia dejar un encoder huerfano** que ocupaba el puerto para siempre. Ahora
  `start()` rechaza arrancar si el daemon se esta apagando.

- **El daemon ahora es singleton**: si ya hay uno en marcha, el segundo se niega a arrancar en vez
  de robarle el socket. Antes, dos daemons se peleaban por `/var/run/screenstream.sock`: el segundo
  lo rebindaba y el panel hablaba con el que no tenia el encoder, mostrando `off` mientras se
  estaba emitiendo.
- **El descubrimiento no bloqueaba el daemon**: reiniciar el encoder con el lock cogido dejaba al
  panel sin respuesta durante 5 s ("el daemon no responde"). El reinicio va fuera del lock.
- **La deteccion de "otro encoder" no funcionaba en UDP** (en UDP no se abre ningun puerto local):
  ahora se buscan los procesos ffmpeg que leen fbdev en `/proc`.
- **`subscribe` era un adorno**: ahora el daemon empuja el estado a los suscriptores cuando cambia.
- **El editor de la IP de destino** (4 octetos) y la **pantalla de ayuda** se añadieron al panel.
- **El panel puede arrancar el daemon** si se ha caido, y avisa de que se ha conectado el mando.
- El boton **Y** hace lo que dice el spec (diagnostico) en vez de cambiar valores a escondidas.
- Textos largos (errores, URLs) ya no se salen de la pantalla.

### Añadido

- `console/ipedit.py` y `console/uiactions.py`: logica pura (sin pygame) para el editor de IP y el
  despacho de acciones, testeable en un PC normal.
- `tools/gamelist_entry.py`: escribe la entrada del menu Ports, para que `install.sh` deje la
  aplicacion lista para usar en una consola limpia.
- 45 tests nuevos (116 en total): ciclo de vida del daemon, suscriptores, detector de encoders,
  editor de IP, acciones y geometria del layout.

### Verificado en la consola

- `start` por el socket → `state: on`, 1842 kbps, **30,53 fps** (subida real frente a 29,9 con el
  filtro `realtime`), exactamente **1 encoder** en marcha.
- El stream **sobrevive a la desconexión del cliente**: el encoder sigue con los frames
  subiendo.
- Un cliente que entra con el stream ya iniciado decodifica en **0,58-0,83 s** (con
  `repeat-headers` y sondeo mínimo). Sin `repeat-headers` se quedaba en `non-existing PPS 0`.

## 0.2.1 — 2026-11-28

### Corregido

- **`-x264opts repeat-headers`**: sin esto, un cliente UDP que se unía con el stream ya
  iniciado se quedaba sin los parameter sets (SPS/PPS) y **no decodificaba nunca**
  (`non-existing PPS 0 referenced`). Una TV que conectase después de empezar el stream se
  quedaba en negro. Ahora las cabeceras se repiten en cada keyframe.

### Optimizado

Banco de latencia (`tools/latency-bench.sh`, método del marcador de color, sin artefactos):

| variante | latencia | bitrate | fps |
|---|---|---|---|
| gop4 | 0,982 s | 3568 kbps | 29,89 |
| gop6 | 0,969 s | 2421 kbps | 29,88 |
| gop12 | 0,971 s | 1820 kbps | 29,89 |
| **realtimeoff_gop6** | **0,865 s** | 2674 kbps | 30,27 |
| superfast_gop6 | 1,085 s | 1649 kbps | 29,86 |
| fps24_gop6 | 1,153 s | 320 kbps | 23,90 |

Confirmado en una segunda ronda: `realtimeoff_gop6` 0,841 s frente a `gop6` 1,012 s.

Conclusiones aplicadas como default:

- **Quitar el filtro `realtime`**: ahorra ~130 ms de forma reproducible y sube el fps real de
  29,9 a 30,3. El filtro alinea los timestamps con el reloj de pared, pero ese coste no compensa
  en un stream en vivo.
- **`-g 6`**: el GOP apenas afecta a la latencia (0,982 / 0,969 / 0,971 s para 4 / 6 / 12),
  afecta a la **recuperación** tras perder un paquete (200 ms en vez de 400) y al bitrate
  (3568 / 2421 / 1820 kbps). gop 6 es el punto dulce.
- `superfast` da menos bitrate (1649 kbps) pero más latencia (1,085 s): codifica más despacio.
- 24 fps es lo peor de todo: 1,153 s.

### Añadido

- `tools/latency-bench.sh`: banco de pruebas de latencia (variantes de encoder).
- `tools/red-detector.py`: detector del frame rojo sobre video crudo (el filtro `select` de ffmpeg
  no sirve: su parser se come un nivel de escape y parte la expresión por las comas).

## 0.2.0 — 2026-11-28

Primera versión pública.

### Añadido

- `console/stream.sh`: daemon de streaming con tres modos de salida
  - **udp**: MPEG-TS por unicast a una IP concreta (menor latencia, ~0,57 s medidos)
  - **http**: MPEG-TS por HTTP con `-listen 1` (el cliente inicia; funciona entre redes)
  - **tcp**: H.264 crudo por TCP
- `console/discover.py`: auto-descubrimiento del cliente por UDP/8007. El cliente se anuncia y la
  consola conmuta el destino y reinicia el encoder.
- `console/ports-ScreenStream.sh`: entrada del menú *Ports* de EmulationStation que alterna
  encender/apagar, restaura la política de suspensión y escribe la URL en
  `/userdata/screenstream/url.txt`.
- `install.sh` / `uninstall.sh`: instalación por SSH con comprobaciones previas.
- `tools/announce.sh`: el cliente se anuncia a la consola.
- `tools/measure-latency.sh`: medición de latencia con marcador de color, a prueba de artefactos.
- Descripción e icono de la entrada en el `gamelist.xml` de Ports.

### Notas de implementación

- `-tune zerolatency` y `-bf 0` para que el encoder no acumule frames; `-g 12` para recuperar
  rápido de un paquete perdido.
- `-flush_packets 1 -muxdelay 0 -muxpreload 0` para quitar el buffer del mux MPEG-TS.
- El destino UDP se relee en cada iteración del bucle: un cambio de destino no necesita
  reiniciar el daemon.
- Los scripts matan procesos por PID leyendo `/proc/*/cmdline` en lugar de usar `pkill -f`, que
  se mata a sí mismo cuando el patrón aparece en su propia línea de comandos.

### Limitaciones conocidas

- Solo imagen, sin audio.
- Un solo cliente a la vez (`-listen 1`).
- El modo UDP requiere conocer la IP del cliente (o usar el auto-descubrimiento).
- ffmpeg no puede emitir por *broadcast* y el *multicast* no suele pasar el IGMP snooping del
  router, así que el destino es siempre unicast.

### Latencia medida

| Modo | Latencia |
|---|---|
| UDP | 0,57 s |
| HTTP | ~1,1 s |
| TCP | 3,81 s |
