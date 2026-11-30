# ScreenStream para KNULLI

[![CI](https://github.com/vdirienzo/screenstream-knulli/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vdirienzo/screenstream-knulli/actions/workflows/ci.yml)

[English](README.md) · **Español**

Envía la pantalla de tu consola KNULLI a una TV, un monitor o un PC **por WiFi**, en tiempo real.

![La pantalla de inicio en la consola: transmitiendo por RTP, con la dirección que hay que abrir en la TV o el PC](docs/console-ui.png)

![La pantalla de configuración: Conexión, Destino, Calidad, Audio, Idioma y Avanzado](docs/console-settings.png)

![Cómo verlo: la guía de mpv en un PC, con el comando exacto para la conexión actual](docs/console-help.png)

*Arriba, el inicio mientras transmite por RTP; en el medio, la configuración; abajo, una de las
guías de Cómo verlo.*

La única salida de vídeo de la consola es el HDMI, así que el cable siempre es una opción — pero si
la consola está en una repisa y la TV en el sofá, esto te salva. Con un juego corriendo, un frame
tarda **~0,06 s** desde que la consola lo captura hasta que está decodificado en un PC; en pantalla
se ve en **~0,15 s con mpv** y en 0,20-0,27 s con un VLC afinado (ver
[Rendimiento](#rendimiento-qué-se-midió-y-qué-se-eligió)). También puede ir el sonido del juego
(*Configuración → Audio*, experimental), y el panel está en siete idiomas.

---

## La interfaz

`START → Ports → ScreenStream` abre un panel a pantalla completa en la propia consola. Se maneja
como cualquier menú de consola: **nada cambia hasta que confirmas con A**, y **B** siempre vuelve
atrás sin tocar nada.

**Inicio:** el estado (transmitiendo / detenido / error), a dónde se envía (o qué equipo está
conectado), el bitrate y los fps reales, y **la dirección exacta que hay que abrir en la TV o el
PC** (en RTP, la ruta del `stream.sdp` en la carpeta compartida de la consola). Debajo:
*Iniciar/Detener transmisión* (A la enciende o la apaga), *Configuración*, *Idioma*, *Cómo verlo* y
*Salir*.

**Cómo verlo** (SELECT, desde cualquier pantalla): una guía por aplicación, con el comando o el
enlace exacto para la conexión y el sonido actuales: *mpv en una PC* (el menor retraso), *VLC en
una PC* (dónde están su caché y su reloj), *Una TV o un celular* (VLC para Android TV, Android o
iPhone, o Kodi) y *Si no llega nada* (red, puertos del firewall, destino, anunciar el PC).

**Configuración** (START desde el inicio; otra vez START vuelve al inicio):

| Opción | Qué es |
|---|---|
| **Conexión** | *Enviar a un dispositivo (UDP)*, el de menor retraso; *Abrir desde la TV (HTTP)*, funciona con cualquier reproductor; *TCP (avanzado)*; o *RTP + SDP (avanzado)*, el menor retraso con mpv o ffplay (ver [los modos](#qué-hace)) |
| **Destino** | solo en UDP y RTP: la TV o PC que recibe la imagen; un equipo que se anunció en la red, o la IP escrita a mano con la cruceta |
| **Calidad** | *Fluida* (30 fps), *Equilibrada* (24 fps, deja más CPU al juego) o *Ligera* (20 fps, para un Wi-Fi lento o un juego exigente) |
| **Audio** | *Desactivado* (por defecto, solo imagen: el menor retraso) o *Activado* (**experimental**: también el sonido del juego, en Opus; los reproductores retrasan la imagen para sincronizarla, ver [Con sonido](#con-sonido)). No está en TCP, que lleva H.264 crudo |
| **Avanzado** | puerto (cifra a cifra), cuadros por segundo, cuadros clave (GOP) y *Restablecer valores recomendados* (puerto 8008, 30 fps, la imagen entera renovada cada 15 cuadros) |

| Botón | |
|---|---|
| **A** | elegir / confirmar |
| **B** | volver sin tocar nada (en el inicio: salir a EmulationStation; **el stream sigue emitiendo**) |
| **START** | abrir la configuración (desde el inicio) / volver al inicio (desde un menú) |
| **SELECT** (o **FN**) | cómo verlo: una guía por aplicación |
| **Y** | diagnóstico (frames, dup/drop, reinicios del encoder, uptime, mandos, último botón) |
| **↑ ↓** | moverse por la lista; en los editores, cambiar la cifra (puerto) o el número (IP) |
| **← →** | en los editores, elegir la cifra (puerto) o el número (IP) |
| **L1 / R1** (o **L2 / R2**) | −10 / +10 en los editores |

### Idiomas

El panel está en **inglés** (por defecto), **español latinoamericano**, **portugués de Brasil**,
**francés**, **italiano**, **alemán** y **ruso**. Sigue el idioma de KNULLI (`system.language` en `/userdata/system/knulli.conf`) y se
puede forzar desde *Inicio → Idioma* (la fila muestra el idioma en uso). Las traducciones son catálogos **gettext**
(`console/locale/*.po`), editables con Poedit o Weblate; `tools/i18n-update.sh` regenera la
plantilla tras cambiar textos y `python3 tools/preview.py <dir>` dibuja en PNG las pantallas
principales de cada idioma sin necesidad de la consola. Los tests dibujan cada pantalla, en cada
estado e idioma, con la fuente de la consola (DejaVu, que tiene cirílico) y fallan si un texto no
entra en 640×480 o pisa a otro: el alemán y el ruso son hasta un 40 % más largos que el inglés.

---

## Lo que hay debajo

- **`screencastd.py`** — el daemon. Es dueño del encoder (lo arranca, lo vigila, lo relanza con
  backoff si muere) y expone un **socket Unix de control** con protocolo JSON. Sobrevive a que la
  interfaz se cierre: puedes salir a EmulationStation, jugar, y la TV sigue mostrando la consola.
- **`ui.py`** — la app pygame. Es un cliente del socket: pide el estado, manda los cambios y
  dibuja. Redibuja solo cuando algo cambia (escribir 1,2 MB por frame en `fb0` son 37 MB/s y el
  encoder ya ocupa un núcleo).
- **`menu.py` / `layout.py` / `inputmap.py` / `uiactions.py`** — lógica pura, sin pygame, para
  poder testearla en un PC normal.

**El daemon no está en el camino de los datos.** ffmpeg escribe directo al transporte: si el
daemon reenviara el MPEG-TS, el pipe de 64 KB añadiría ~170 ms de búfer y habría que reensamblar
paquetes TS (riesgo de corrupción). Las métricas salen del `-progress` del propio ffmpeg.

---

## Qué hace

- Captura el framebuffer de la consola (`/dev/fb0`) y lo codifica a **H.264** con x264.
- Lo envía por la red de cuatro formas (*Configuración → Conexión*; el puerto por defecto es el
  8008):

| Conexión | Qué viaja | Quién inicia | Destino | Qué se abre en la TV o el PC |
|---|---|---|---|---|
| *Enviar a un dispositivo (UDP)* | MPEG-TS por UDP (unicast) | la consola envía | hace falta | `udp://@:8008` |
| *Abrir desde la TV (HTTP)* | MPEG-TS por HTTP | la TV o el PC se conecta | no hace falta | `http://<IP-consola>:8008/stream.ts` |
| *TCP (avanzado)* | H.264 crudo por TCP | la TV o el PC se conecta | no hace falta | `tcp://<IP-consola>:8008` |
| *RTP + SDP (avanzado)* | H.264 crudo por RTP | la consola envía | hace falta | `stream.sdp`, de `smb://<IP-consola>/share/screenstream/stream.sdp`, o `tools/watch.sh --mode rtp` en un PC |

- **START → Ports → ScreenStream** abre el panel de control: se enciende y se apaga desde ahí, y
  se cambian la conexión, el destino, la calidad y el sonido, y en *Avanzado* el puerto, los fps y
  el GOP.
- La consola te muestra la **dirección exacta** que tienes que abrir (también en
  `smb://<IP-consola>/share/screenstream/url.txt`).
- En UDP y RTP, un PC de la red puede anunciarse (UDP, puerto 8007) y la consola pasa a enviarle
  el stream a él.

- **Sonido** (*Configuración → Audio*, apagado por defecto): la consola graba el monitor de la
  salida por defecto de PipeWire — lo que esté sonando por su parlante o por el HDMI — y lo envía en
  **Opus** (96 kbps, cuadros de 20 ms, `lowdelay`), el códec de menor retraso. En UDP y HTTP va en el
  mismo MPEG-TS; en RTP, en una segunda sesión dos puertos más arriba (el mismo `stream.sdp`
  describe las dos). TCP lleva solo H.264 crudo. Con sonido, el reproductor sincroniza la imagen
  con él: ver [lo que cuesta](#con-sonido).

No hay mando a distancia ni interacción con lo que ves en la TV.

---

## Requisitos

- Consola con **KNULLI** y SoC **Allwinner H700** (RG35XX H, RG35XX SP, RG35XX Plus, RG40XX H,
  RG40XX V). No hay nada propio del H700: hace falta `ffmpeg` con libx264, `python3` con pygame y
  `/dev/fb0`. El instalador comprueba que pygame y ffmpeg estén en la consola.
- La TV (o el PC) en la **misma red WiFi** que la consola.
- Para instalar: un PC con `bash`, `ssh`, `scp`, `setsid` y `python3`, y acceso SSH a la consola.

---

## Instalación

```bash
git clone https://github.com/vdirienzo/screenstream-knulli.git
cd screenstream-knulli
SCREENSTREAM_PASS=linux ./install.sh
```

Por defecto conecta con `root@192.168.100.212`. Para otra consola:

```bash
SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `SCREENSTREAM_HOST` | `192.168.100.212` | IP de la consola |
| `SCREENSTREAM_USER` | `root` | usuario SSH |
| `SCREENSTREAM_PASS` | (vacío) | contraseña SSH; en la práctica hace falta: los scripts entran solo con contraseña (`PubkeyAuthentication=no`), no con clave |
| `SCREENSTREAM_MODE` | `udp` | conexión inicial: `udp`, `http`, `tcp` o `rtp` |
| `SCREENSTREAM_PORT` | `8008` | puerto del stream |
| `SCREENSTREAM_TARGET` | (vacío) | destino inicial en UDP/RTP; vacío: el primer equipo que se anuncie |
| `SCREENSTREAM_NO_START` | `0` | `1`: no arrancar el daemon al terminar |

`SCREENSTREAM_MODE`, `SCREENSTREAM_PORT` y `SCREENSTREAM_TARGET` solo se usan en la primera
instalación: si ya hay un `config.json` en la consola, se respeta tal cual. Después se cambian
desde el panel.

Para desinstalar: `./uninstall.sh` (mismas `SCREENSTREAM_HOST`, `SCREENSTREAM_USER` y
`SCREENSTREAM_PASS`). Borra todo lo instalado, `config.json` incluido; la entrada de Ports queda en
`/userdata/roms/ports/gamelist.xml` y se borra a mano.

---

## Uso

### 1. En la consola

**START → Ports → ScreenStream** abre el panel de control. Ahí:

- **A** sobre *Iniciar transmisión* enciende el stream (y sobre *Detener transmisión* lo apaga).
- **B** vuelve a EmulationStation. **El stream sigue emitiendo** (el daemon vive aparte).
- El panel te dice el estado real, el bitrate, los fps y **la dirección que hay que abrir en la
  TV**; **SELECT** abre *Cómo verlo*: una guía por aplicación con el comando exacto para la
  conexión elegida.

Los detalles de la interfaz están en [La interfaz](#la-interfaz).

### 2. En la TV o el PC

En un PC lo más rápido es `tools/watch.sh`, que abre el reproductor con sus flags de baja latencia
(el primero que encuentre: mpv, ffplay, VLC). Acepta `--mode udp|http|tcp|rtp`, `--host`, `--port`,
`--player`, `--print` y `--audio` (si la consola envía sonido: mpv con `--video-sync=desync`, y el SDP
de RTP con la sesión de Opus):

```bash
tools/watch.sh --mode udp --port 8008                      # mpv, ~0,16 s en pantalla
tools/watch.sh --player ffplay --mode udp --port 8008      # ~0,18 s
tools/watch.sh --mode rtp --host 192.168.100.212           # RTP + SDP, ~0,15 s en pantalla (lo más rápido)
tools/watch.sh --player vlc --mode http --print            # solo imprime el comando
tools/watch.sh --mode rtp --host 192.168.100.212 --audio   # con el sonido del juego
```

A mano. Latencia **tal como se ve en la pantalla del PC** (`tools/glass.py`: la consola pinta su
reloj y a cada reproductor se le pide una captura del frame que está mostrando), UDP / HTTP / RTP:

| Reproductor | Comando | En pantalla |
|---|---|---|
| **mpv** | `mpv --profile=low-latency --untimed udp://@:8008` (RTP: añade `'--demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp]'` y abre `stream.sdp`) | **0,16 / 0,18 / 0,15 s** |
| **VLC** | `vlc --network-caching=60 --clock-jitter=0 --avcodec-threads=1 --no-drop-late-frames --no-avcodec-hurry-up udp://@:8008` (HTTP: `--network-caching=100 --clock-jitter=0 --avcodec-threads=1 http://192.168.100.212:8008/stream.ts`) | 0,20-0,24 / 0,24 / 0,27 s (con un juego corriendo) |
| **ffplay** | `ffplay -fflags nobuffer -flags low_delay -framedrop -sync ext udp://@:8008` | ~0,18 s (su tubería, sin la ventana) |
| VLC tal cual (sin flags) | — | 1,25 / 1,16 / 1,33 s |
| mpv tal cual (sin flags) | — | 0,94 / 1,03 / 1,24 s |
| **Kodi** | Fuentes → Red → Añadir URL → `http://192.168.100.212:8008/stream.ts` | — |
| **Android TV / Fire TV** | VLC o MX Player → abrir la URL | — |

En RTP el reproductor necesita el `stream.sdp` (el códec y el puerto): la consola lo deja en
`smb://<IP-consola>/share/screenstream/stream.sdp`, y `watch.sh --mode rtp` genera uno equivalente
en el PC, así que no hace falta copiarlo.

Los flags de VLC **importan**: sin ellos, el reproductor mete un segundo de búfer y parece lento.
Están medidos con un juego corriendo (`tools/glass.py --juego`); `tools/watch.sh --player vlc` los
usa:

```bash
--network-caching=60       # búfer de red (VLC por defecto: 1000 ms). HTTP/TCP: 100 (60 daba picos)
--clock-jitter=0           # si no, VLC agranda su búfer cada vez que el reloj llega tarde,
                           # y nunca lo vuelve a achicar
--avcodec-threads=1        # si no, decodifica con 6 hilos por frames, que retienen frames
--no-drop-late-frames --no-avcodec-hurry-up    # UDP/RTP: sin tirones por frames descartados
```

En la ventana de VLC los mismos ajustes están en *Herramientas → Preferencias → Mostrar ajustes:
Todo*: *Entrada / Códecs → Caché de red* y *Clock jitter*, *Entrada / Códecs → Códecs de vídeo →
FFmpeg → Hilos* y *Apurar*, y *Vídeo → Descartar cuadros tardíos*. Aun afinado, VLC a veces se traba
unos segundos (más o menos 1 de cada 5 tandas en las mediciones, con cualquier combinación de
flags): para la latencia más baja y más estable, mpv.

### 3. UDP y RTP necesitan una IP concreta

En UDP y RTP la consola solo puede enviar **a una IP**: ffmpeg no puede hacer *broadcast* (no
activa `SO_BROADCAST`) y el *multicast* no suele pasar el IGMP snooping del router.

Por eso hay auto-descubrimiento: desde cualquier PC de la misma red, anúnciate y la consola te
manda el stream sola (cambia el destino y arranca o reinicia el stream).

```bash
./tools/announce.sh                  # o:  echo x | nc -u -w1 192.168.100.212 8007
```

Una TV no puede anunciarse: averigua su IP en el router y escríbela en *Configuración → Destino →
Escribir la IP a mano…*.

**Alternativa**: usa la conexión **HTTP** (*Configuración → Conexión → Abrir desde la TV (HTTP)*),
que funciona desde cualquier IP sin anunciarse y, con el mismo receptor, tiene casi la misma
latencia que UDP (ver [Ajustes del sistema](#ajustes-del-sistema)).

---

## Rendimiento: qué se midió y qué se eligió

Todo lo de esta sección sale del banco de latencia (`tools/bench.py`, sesión del 2026-11-29,
RG40XX-H con KNULLI, Wi-Fi de 5 GHz, 3 rondas por variante, reloj consola/PC medido por UDP con
±1,5 ms): un marcador de color puro en el framebuffer y su llegada al receptor, sin depender de los
timestamps del contenedor. Los datos crudos están en `docs/bench-2026-11-29.json`.

**Límite del banco:** la pantalla de prueba es negra y roja, sin movimiento, así que el stream va a
~0,1 Mbps. Las latencias y la CPU son el **mejor caso**: un juego con movimiento sube el bitrate
(2,5-3 Mbps medidos con EmulationStation) y la CPU del encoder.

### El hardware real

- **Allwinner H700 (familia H616): 4× Cortex-A53 a 1,512 GHz**, 973 MB de RAM, GPU Mali-G31,
  governor `schedutil`. *(No es un A55/G52: eso es otro SoC.)* El governor baja los núcleos a
  **480-1008 MHz con carga** y los vuelve a subir a 1,704 MHz en reposo: las cifras de CPU de
  abajo se midieron con la consola ocupada (un juego corriendo), que es más o menos el doble de lo
  que cuesta el mismo trabajo con la consola descargada. Las proporciones entre opciones no
  cambian.
- **No hay encoder de vídeo por hardware usable**: ffmpeg 7.1.1 lista `h264_v4l2m2m`, pero no
  hay `/dev/video*` (solo `v4l-subdev*`); el motor Cedar (`/dev/cedar_dev`) requiere la libcedarc
  propietaria de Allwinner. Se codifica con **libx264 por software**: ~1,3 núcleos a 30 fps.
- **La conversión de color es el mayor coste individual** (BGRA→YUV420p, ~0,3-0,6 núcleos según
  el reloj). No se puede evitar dentro de ffmpeg: swscale no tiene conversor «unscaled» de
  BGRA→YUV420p, el demuxer `fbdev` solo ofrece `-framerate`, y el escalador del propio H700 (G2D)
  no está expuesto en este kernel. Medido: todos los `-sws_flags`, todos los `scale` al mismo
  tamaño y `-pix_fmt` la mueven menos de 0,04 núcleos (ruido).
- **Wi-Fi RTL8821CS** (SDIO), 5 GHz, PHY 434 Mbit/s. TCP consola → PC: 10-16 Mbps con el ahorro de
  energía (lo que deja KNULLI), 27-28 Mbps sin él.

### Arquitectura

ffmpeg hace todo el trabajo pesado (captura de `fbdev`, x264 `ultrafast` + `zerolatency`, sin
B-frames, refresco intra periódico en vez de cuadros clave, y el transporte); Python solo lo vigila
y habla con el panel. Un encoder en Python puro no llega a 30 fps en un A53, y GStreamer no viene
en KNULLI: ffmpeg es lo único disponible que va en tiempo real. El daemon no está en el camino de
los datos: ffmpeg escribe directo al transporte (UDP, HTTP, TCP o RTP).

### Latencia por receptor y transporte

| Variante | Latencia (mediana, min-max) |
|---|---|
| **RTP + mpv** | **0,116 s** (0,116-0,118) |
| UDP (MPEG-TS) + mpv | 0,143 s (0,139-0,153) |
| RTP + ffmpeg con los flags de ffplay | 0,157 s (0,147-0,171) |
| UDP + ffmpeg con los flags de ffplay | 0,194 s (0,183-0,198) |
| UDP + ffmpeg sin flags (el receptor del banco antiguo) | 0,716 s (0,704-0,790) |

- **El receptor es la mayor parte de la latencia**: el mismo stream tarda 0,72 s con ffmpeg sin
  flags y 0,14 s con mpv. Los "0,85 s" que medía el banco antiguo eran sobre todo su receptor.
- **RTP ahorra ~30-40 ms** frente a MPEG-TS (no hay PCR ni búfer del demuxer).
- mpv se midió con `--untimed` (cada frame en cuanto se decodifica) y "ffmpeg con los flags de
  ffplay" es ffmpeg con `-fflags nobuffer -flags low_delay` volcando vídeo crudo: es la tubería de
  ffplay sin su ventana.
- **VLC no se pudo medir automáticamente**: su filtro de capturas con salida de vídeo ficticia
  descarta frames por sí mismo. Siempre mantiene un búfer (`--network-caching`): para la menor
  latencia, mpv o ffplay.

### En la pantalla del PC (de cristal a cristal)

Medido con `tools/glass.py` (2026-11-29): la consola pinta su propio reloj como un código de barras
con una franja en movimiento (para que el stream tenga movimiento), la app real lo emite, y en el
PC se abre cada reproductor con su ventana y se le pide una captura del frame que está **mostrando**.
Latencia = hora del PC de la captura - hora de la consola en ese frame, corregida por el desfase de
reloj (medido por UDP).

| Receptor | UDP | HTTP | RTP |
|---|---|---|---|
| ffmpeg, solo decodificar (consola + red + decodificación) | 0,179 s | 0,191 s | 0,170 s |
| **mpv `--profile=low-latency --untimed`** | **0,160 s** | **0,182 s** | **0,151 s** |
| VLC `--network-caching=100` | 0,356 s | 0,304 s | 0,455 s |
| VLC tal cual | 1,249 s | 1,162 s | 1,328 s |
| mpv tal cual | 0,942 s | 1,025 s | 1,239 s |

- La consola entrega un frame decodificado en **0,17-0,19 s** en todos los modos; el resto es el
  reproductor.
- **VLC congelaba la imagen por UDP con un búfer corto** mientras el reloj del MPEG-TS (PCR) salía
  en el mismo instante que cada frame (`-muxdelay 0`: el decodificador no tenía margen). Medido con
  búfer de 100 ms: 0 y 0,1 s congelaban (latencia creciendo 1 s por segundo), 0,2 s es estable en
  0,36 s. UDP usa ahora `-muxdelay 0,2`; HTTP sigue en 0, porque por TCP VLC es estable así (0,30 s)
  y 0,2 solo añade retraso. mpv y ffplay no cambian.

### Con un juego real (Aliens en MAME)

`tools/glass.py --juego` lanza un juego y mide con él en vez de con un reloj pintado: la consola
guarda una miniatura de 64x48 de cada frame con su hora (`tools/glass_ref.py`) y el frame que
muestra cada reproductor se empareja contra ellas. También muestrea el CPU. Las variantes del
encoder se miden en rondas alternadas, para que el contenido del juego no sesgue la comparación. Aquí la latencia empieza
cuando la consola captura el frame, no cuando el juego lo dibuja (hasta un frame antes): no se
compara directamente con la tabla del reloj pintado de arriba; las comparaciones de abajo sí.

| Receptor (2026-11-29, con el juego) | UDP | HTTP | RTP |
|---|---|---|---|
| ffmpeg, solo decodificar (consola + red + decodificación) | 0,066 s | 0,062 s | 0,056 s |
| VLC con los flags de arriba | 0,20-0,24 s | 0,238 s | 0,274 s |

| Cambio en el encoder (UDP, VLC) | Resultado |
|---|---|
| **Sin el filtro `fps`** (retenía un frame; `-r` mantiene el ritmo) | 0,241 → 0,204 s |
| **Refresco intra + VBV** (`-intra-refresh 1 -maxrate 6M -bufsize 300k`) en vez de un cuadro clave cada 6 frames | la misma latencia (0,22-0,24 frente a 0,24-0,27 s), todos los frames de un tamaño parecido y ningún frame perdido en ninguna ronda |
| Refresco intra cada 6 frames en vez de 15 | peor: p90 0,41-0,53 s y frames perdidos (descartado) |
| `-muxdelay 0.05 -pcr_period 20` | VLC baja a 12 fps (descartado) |
| `-threads 3` | no ahorra CPU (descartado) |

- De la captura al frame decodificado en el PC hay ahora **~0,06 s**: todo lo que pasa de eso es el
  búfer del reproductor.
- Con el juego la consola va al 260-295 % de 400: el emulador ~85 %, el encoder 110-140 %.
- Son las mismas decisiones que toma el estado del arte para streaming de juegos (Sunshine/Moonlight
  con x264: `zerolatency`, sin B-frames, VBV de un frame), y el manual de mpv recomienda
  `--profile=low-latency --untimed` para una fuente en vivo sin audio a ritmo constante, que es
  este stream.

### Con sonido

Medido con Aliens corriendo (2026-11-29), *Configuración → Audio → Activado*:

| Receptor | Sin sonido | Con sonido |
|---|---|---|
| ffmpeg, solo decodificar, UDP | 0,066 s | 0,37-0,49 s |
| ffmpeg, RTP (el sonido en su propia sesión) | 0,056 s | 0,04 s ignorando el sonido, 0,19 s sincronizando con él |
| VLC, UDP o RTP, cualquier caché | 0,20-0,27 s | no pudo mostrar la imagen (perdió casi todos los frames) |

- **Lo que se arregló en el camino.** ffmpeg pone en cero cada entrada por separado y PipeWire
  arranca un instante después que la pantalla, así que ffmpeg 7 retenía la imagen para mantenerlas
  juntas (0,85 s, 1,7 fps). `-isync 0` las alinea, porque las dos usan el reloj del sistema: 0
  frames duplicados en vez de ~100 en 8 s. Y en silencio, Opus en VBR genera paquetes diminutos que
  el muxer del TS juntaba hasta 100 ms, así que el sonido va en CBR, un paquete por PES.
- **De dónde viene el retraso con sonido (medido el 2026-11-29, mismo stream y mismo segundo).**
  Es el **reproductor**, no la consola: los paquetes de vídeo llegan al PC con
  `llegada − marca = 0 ± 9 ms`, y el sonido y la imagen dentro del MPEG-TS están a 10-20 ms. Lo
  que cuesta el retraso es que el reproductor retenga la imagen hasta que el sonido la alcance:

  | mpv, UDP con sonido | Retraso de la imagen |
  |---|---|
  | `--no-audio --untimed` | 0,200 s |
  | por defecto (`--video-sync=audio`) | **1,364 s** |
  | `--video-sync=desync` | **0,210 s** |
  | `--untimed` a secas | 1,597 s (no arregla nada) |

  `--video-sync=desync` es lo que hacen Moonlight y Sunshine: el sonido conserva su reloj y la
  imagen no lo espera. La guía del panel y `watch.sh --audio` lo usan.
- **Dos modos no son fiables con sonido** (medido): en **HTTP** el sonido y la imagen no se
  mantienen sincronizados (el reproductor ve el sonido a 7,5 s de la imagen) y en **RTP** el
  sonido va en otra sesión con su propio reloj (la imagen llegó 8,8 s tarde una vez de siete).
  **Usa UDP con sonido**, y la opción sigue siendo **experimental y viene apagada**.

### El retraso de HTTP/TCP, medido

Con un receptor que va al ritmo de las marcas de tiempo (como un reproductor) y que se conecta 4 s
después de arrancar el stream:

| Pipeline | Latencia | fps del encoder |
|---|---|---|
| antiguo (`setpts=N/fps`) | **3,741 s** (3,703-3,750) | ~39 (se pone al día) |
| nuevo (reloj de captura) | **0,611 s** (0,596-0,622) | 29,8 |

El antiguo heredaba la espera: es lo que llevó a VLC a más de 30 s de retraso. Con el nuevo, la
latencia de HTTP es la misma que la de UDP con ese receptor (0,596 s).

### Perfiles (Configuración → Calidad)

| Perfil | fps / GOP | Latencia | CPU del encoder |
|---|---|---|---|
| **Fluida** (máxima fluidez) | 30 / 15 | 0,194 s | 130 % |
| **Equilibrada** | 24 / 12 | 0,233 s | 121 % |
| **Ligera** (Wi-Fi lento o juego exigente) | 20 / 10 | 0,286 s | 106 % |

El GOP es el período del refresco intra: la imagen entera se renueva cada medio segundo en los
tres. La latencia y el CPU son del banco (pantalla estática, receptor ffmpeg), medidos con un cuadro
clave cada 6 frames; con un juego, ver la sección siguiente.

### Ajustes del sistema

- **Ahorro de energía del Wi-Fi** (`wifi_powersave_off` en `config.json`, por defecto `false`).
  En UDP no cambia la latencia (0,183 s con, 0,179 s sin); en HTTP ahorra ~22 ms (0,199 frente a
  0,177 s), y duplica el caudal TCP. Si se activa, el daemon lo quita al emitir y lo restaura al
  parar (no si se mata con `kill -9`).
- **Prioridad del encoder** (`encoder_nice`, por defecto `0`). Con 3 núcleos ocupados (como un
  emulador pesado) la latencia sube de 0,19 a 0,35 s, y subir la prioridad **no la mejoró**
  (0,345 / 0,438 / 0,451 s con nice 0 / -5 / -10). Por defecto, el juego no pierde CPU.
- **Las marcas de tiempo salen del reloj de captura** (`-use_wallclock_as_timestamps`): ver la
  tabla de HTTP/TCP. Al reiniciarse el encoder por un cambio de ajuste, `+initial_discontinuity`
  le dice al reproductor que resincronice.
- **Reconexión en HTTP/TCP**: ffmpeg sale cada vez que se desconecta un reproductor y el daemon lo
  relanza. Su espera crecía 1, 4, 30, 30... s y no volvía a bajar (reabrir VLC podía costar 30 s);
  ahora crece 1, 2, 4, 8, 30 s y vuelve al principio tras una tanda de más de 10 s.
- **Firewall del PC**: tiene que dejar entrar el puerto UDP del stream (en RTP también el
  siguiente, para RTCP, y con sonido los dos siguientes). Por ejemplo `sudo ufw allow 8000:8011/udp`.

Para repetir la medición (para EmulationStation unos ~20 minutos y lo restaura al terminar):

```bash
python3 tools/bench.py --dry-run                     # las variantes y su comando de ffmpeg
SCREENSTREAM_PASS=linux python3 tools/bench.py       # la sesión completa
```

---

## Problemas frecuentes

**No llega nada a la TV.**
- La TV debe estar en la **misma red** que la consola. En redes de invitados el router aísla
  en un solo sentido y la consola no puede empujar nada.
- Si el cliente es un PC con `ufw` activo (`ufw status verbose` → `deny (incoming)`), hay que
  abrir el puerto: `sudo ufw allow 8008/udp` (en RTP, también el 8009 para RTCP).
- En UDP y RTP, la IP de destino debe ser la del cliente: usa `./tools/announce.sh` o
  *Configuración → Destino*.

**1-2 s de retraso, cambies lo que cambies en la consola.**
- Es el **búfer del reproductor**, no la consola. Medido en pantalla: la parte de la consola
  (captura, codificación, red y decodificación) son 0,17-0,19 s; VLC tal cual añade ~1 s
  (`network-caching` de 1000 ms) y mpv tal cual también (su caché de red).
- Usa `tools/watch.sh`, o los flags de la tabla de arriba: mpv baja a 0,15-0,18 s y VLC a
  0,20-0,27 s.
- En la ventana de VLC: ver [los flags de VLC](#2-en-la-tv-o-el-pc) para saber dónde está cada uno
  en las preferencias; como mínimo *Herramientas → Preferencias → Mostrar ajustes: Todo → Entrada /
  Códecs → Caché de red (ms)* = 60 (100 en HTTP).
- TCP es H.264 crudo sin marcas de tiempo: los reproductores no pueden ir a su ritmo. Mejor UDP, RTP
  o HTTP.
- El caudal del WiFi no suele ser el límite: TCP consola → PC da 10-16 Mbps con el ahorro de
  energía y 27-28 Mbps sin él, y el stream midió 2,5-3 Mbps con EmulationStation (más en un juego
  con mucho movimiento). Si el Wi-Fi va justo, prueba la calidad *Ligera*.

**No se oye nada en el PC o la TV.**
- Actívalo en *Configuración → Audio* (viene apagado). TCP no lleva sonido: usa UDP, HTTP o RTP.
- En RTP, abre el `stream.sdp` de la consola (describe también el sonido) o usa
  `tools/watch.sh --mode rtp --audio`; el firewall del PC tiene que dejar entrar los puertos 8008-8011.
- mpv con `--untimed` no arregla nada con sonido (medido: 1,597 s). Lo que hace falta es que la
  imagen no espere al reloj del audio.
- **Usa UDP con sonido.** En HTTP el sonido y la imagen no se mantienen sincronizados (medido: el
  reproductor ve el sonido a 7,5 s de la imagen) y en RTP el sonido va en otra sesión con su
  propio reloj (medido: la imagen llegó 8,8 s tarde una vez de siete).
- En mpv, la imagen no debe esperar al reloj del audio: `--video-sync=desync` (medido: 0,21 s con
  sonido, frente a 1,36 s con el valor por defecto de mpv). Es lo que hacen la guía del panel y
  `watch.sh --audio`.

**La pantalla de la consola se queda en negro al mirarla desde la TV.**
- Es normal que el framebuffer se vea distinto; el emulador sigue en la consola.

**Solo se puede ver en un dispositivo a la vez.**
- Es el diseño: en HTTP y TCP `-listen 1` acepta una sola conexión (reinicia el stream para
  cambiarla); en UDP y RTP la consola envía a una sola IP de destino.

**La consola se suspende y se corta el stream.**
- ScreenStream no toca el ahorro de batería de KNULLI. Si la consola se duerme mientras emite,
  desactiva la suspensión (`knulli-settings-set system.batterysaver.extendedmode none` por SSH) y
  restáurala cuando termines.

**El panel dice que el servicio de ScreenStream no responde.**
- Al pulsar A sobre *Iniciar transmisión* el panel intenta arrancarlo él mismo. El registro del
  daemon está en `/tmp/screenstreamd.log`, en la consola.

**No aparece la entrada en el menú de Ports.**
- Reinicia EmulationStation (se relee el `gamelist.xml`).

---

## Cómo está hecho

```
console/screencastd.py       daemon: ffmpeg, socket de control, métricas, descubrimiento
console/ui.py                app pygame: lee el mando, habla con el socket, dibuja
console/layout.py            layout puro (estado -> operaciones de dibujo)
console/inputmap.py          mapa de entradas del mando (evento pygame -> botón)
console/uiactions.py         qué hace cada botón (botón -> acción de navegación)
console/menu.py              menús del panel (máquina de estados pura)
console/ipedit.py            editor de la IP de destino
console/ScreenStream.sh      launcher de ES: asegura el daemon y abre la UI
console/sscfg.py             config.json: carga, validación, guardado atómico
console/ssmetrics.py         métricas del encoder (fichero -progress de ffmpeg)
console/ssclients.py         cliente conectado (parseo de /proc/net/tcp)
console/ssproto.py           protocolo JSON del socket de control
console/sswifi.py            ahorro de energía del Wi-Fi (iw)
console/i18n.py              idiomas (gettext) y console/locale/*.po
install.sh / uninstall.sh    instalación por SSH
tools/watch.sh               abre mpv / ffplay / VLC con baja latencia
tools/glass.py               latencia en la pantalla del PC; --juego mide con un juego real
tools/glass_painter.py       pinta el reloj de la consola como código de barras (para glass.py)
tools/glass_ref.py           miniaturas por frame y CPU en la consola (para glass.py --juego)
tools/bench.py               banco de latencia v2 (mide el comando del daemon)
tools/announce.sh            el cliente se anuncia a la consola
tools/gamelist_entry.py      escribe la entrada de Ports en gamelist.xml
tools/latency-bench.sh       banco de latencia antiguo (histórico)
tools/measure-latency.sh     primera medición de latencia, de una sola vez (histórico)
tools/red-detector.py        detector del frame rojo (vídeo crudo)
tools/po2mo.py               compila las traducciones (sin GNU gettext)
tools/i18n-update.sh         regenera la plantilla de traducciones
tools/preview.py             dibuja las pantallas del panel en PNG
tests/                       tests (pytest, en un PC normal)
```

Detalles que costaron tiempo:

- **`/dev/tty0` no se ve en el LCD** de estos dispositivos (no hay `fbcon` en el dmesg), así que
  el feedback del launcher va a un fichero, no a la pantalla.
- **`pkill -f "ffmpeg..."` se mata a sí mismo** si el patrón aparece en su propia línea de
  comandos. En los scripts se mata por PID leyendo `/proc/*/cmdline`.
- **Sin `-x264opts repeat-headers`**, un cliente que entra con el stream ya iniciado se queda sin
  los parameter sets (SPS/PPS) y **no decodifica nunca** (`non-existing PPS 0 referenced`). Una TV
  que conectase tarde se quedaba en negro.
- **El filtro `select` de ffmpeg no sirve** para detectar frames: su parser se come un nivel de
  escape y las comas de la expresión la parten en trozos. Por eso el detector lee vídeo crudo.
- **El rojo del framebuffer no es `(255,0,0)`** sino `(253,0,0)`: la conversión entrega 253 y una
  comparación exacta nunca detectaría el marcador.
- **Los 5 s que se ven al abrir un stream con ffmpeg no son latencia**: el demuxer MPEG-TS de
  ffmpeg tiene `analyzeduration=5s` por defecto, y al medir con ffmpeg como receptor aparecen 5 s
  falsos. Con `-analyzeduration 100000` el primer frame llega en 0,6 s.
- El PCR del MPEG-TS son 33 bits: los timestamps epoch desbordan y dan mediciones absurdas.
- El ancho de cada texto se mide con la fuente real y se ajusta a su hueco (en francés o
  portugués los textos son hasta un 40 % más largos que en inglés): estimarlo a ojo sacaba el
  texto de la pantalla.
- **Con `setpts=N/fps` el reproductor heredaba las esperas**: en HTTP/TCP ffmpeg sondea el
  framebuffer al arrancar, espera al cliente y la captura se pone al día al doble de velocidad
  (medido: 15,9 s de vídeo en 9,5 s). Con las marcas del reloj de captura, tiempo real.
- **Un receptor ffmpeg que vuelca vídeo crudo no va al ritmo de las marcas de tiempo**: decodifica
  tan rápido como llega, así que no ve un retraso de timestamps. Para eso hace falta un receptor
  que vaya a su ritmo (`ffmpeg -readrate 1`, VLC). Ojo: `mpv --vo=image` tampoco va a su ritmo,
  ni siquiera sin `--untimed` (3 s de vídeo en 0,21 s).
- **En un SDP, `c=` es la dirección donde llega el medio** (el receptor). Con la IP de la consola,
  ffmpeg y mpv fallan con `bind failed: Cannot assign requested address`.
- **Con `-probesize 32` un receptor que entra con el stream en marcha no sabe el tamaño** (no ha
  visto un SPS): ffplay se las arregla, pero ffmpeg a vídeo crudo saca basura.
- **El VLC de flatpak tiene su propio `/tmp`**: lo que escribe ahí no aparece en el PC.
- **Medir el reloj de la consola por ssh lo sesga ~0,17 s**: la consola lee su hora al final de un
  handshake de cientos de ms, no en el punto medio. Por UDP, una ida y vuelta de ~3 ms.
- La red de las consolas KNULLI puede ser **WPA2+WPA3**: si no conecta, baja a WPA1+WPA2 o activa
  el servicio experimental `WIRELESS_HYBRID_FIX` en *System Settings → Services*.

---

## Créditos

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** de [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspiró el diseño original del pipeline `fb0 → H.264 → TCP`.
- **Batocera** — base de KNULLI.

Licencia MIT. Ver [LICENSE](LICENSE).
