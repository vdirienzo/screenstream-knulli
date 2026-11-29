# ScreenStream para KNULLI

Envía la pantalla de tu consola KNULLI a una TV, un monitor o un PC **por WiFi**, en tiempo real.

![El panel de ScreenStream en la consola](docs/console-ui.png)

En la consola solo hay un puerto HDMI, así que el cable es una opción — pero si la consola está
en una repisa y la TV en el sofá, esto te salva. La latencia baja de **~0,9 s** en UDP.

---

## La interfaz

`START → Ports → ScreenStream` abre un panel a pantalla completa en la propia consola. Se maneja
como cualquier menú de consola: **nada cambia hasta que confirmas con A**, y **B** siempre vuelve
atrás sin tocar nada.

**Inicio:** el estado (transmitiendo / detenido / error), a dónde se envía, el bitrate y los fps
reales, y **la URL exacta que hay que abrir en VLC**. Debajo: *Iniciar/Detener transmisión* (A la
enciende o la apaga, como siempre), *Configuración*, *Cómo verlo* y *Salir*.

**Configuración** (START desde el inicio o desde cualquier menú):

| Opción | Qué es |
|---|---|
| **Conexión** | *Enviar a un dispositivo (UDP)*, el de menor retraso; *Abrir desde la TV (HTTP)*, funciona con cualquier reproductor; o TCP |
| **Destino** | la TV o PC que recibe la imagen: los equipos que se anunciaron en la red, o la IP escrita a mano |
| **Calidad** | *Fluida* (30 fps), *Equilibrada* (24 fps, deja más CPU al juego) o *Liviana* (20 fps, para un Wi-Fi lento) |
| **Idioma** | automático (el de KNULLI) o English, Español (Latinoamérica), Português (Brasil), Français |
| **Avanzado** | puerto (cifra a cifra), fps, cuadros clave (GOP) y *Restablecer valores recomendados* |

| Botón | |
|---|---|
| **A** | elegir / confirmar |
| **B** | volver (en el inicio: salir a EmulationStation; **el stream sigue emitiendo**) |
| **START** | abrir / cerrar la configuración |
| **SELECT** | cómo verlo en la TV |
| **Y** | diagnóstico (frames, dup/drop, reinicios, uptime, último botón) |
| **↑ ↓** | moverse por la lista / cambiar la cifra en los editores |
| **← →** | elegir la cifra en los editores de IP y puerto |
| **L1 / R1** | ±10 en los editores |

### Idiomas

El panel está en **inglés** (por defecto), **español latinoamericano**, **portugués de Brasil** y
**francés**. Sigue el idioma de KNULLI (`system.language` en `/userdata/system/knulli.conf`) y se
puede forzar desde *Configuración → Idioma*. Las traducciones son catálogos **gettext**
(`console/locale/*.po`), editables con Poedit o Weblate; `tools/i18n-update.sh` regenera la
plantilla tras cambiar textos y `python3 tools/preview.py <dir>` dibuja las pantallas de cada idioma
en PNG sin necesidad de la consola.

---

## Qué es lo que hay debajo

- **`screencastd.py`** — el daemon. Es dueño del encoder (lo arranca, lo vigila, lo relanza con
  backoff si muere) y expone un **socket Unix de control** con protocolo JSON. Sobrevive a que la
  interfaz se cierre: puedes salir a EmulationStation, jugar, y la TV sigue mostrando la consola.
- **`ui.py`** — la app pygame. Es un cliente del socket: pide el estado, manda los cambios y
  dibuja. Redibuja solo cuando algo cambia (escribir 1,2 MB por frame en `fb0` son 37 MB/s y el
  encoder ya ocupa un núcleo).
- **`layout.py` / `inputmap.py`** — lógica pura, sin pygame, para poder testearla en un PC normal.

**El daemon no está en el camino de los datos.** ffmpeg escribe directo al transporte: si el
daemon reenviara el MPEG-TS, el pipe de 64 KB añadiría ~170 ms de búfer y habría que reensamblar
paquetes TS (riesgo de corrupción). Las métricas salen del `-progress` del propio ffmpeg.

---

## Qué hace

- Captura el framebuffer de la consola (`/dev/fb0`) y lo codifica a **H.264** con x264.
- Lo envía por la red de tres formas: **UDP** (unicast), **HTTP** o **TCP**.
- **START → Ports → ScreenStream** abre el panel de control: se enciende y se apaga desde ahí, y
  se cambian modo, destino, puerto, FPS y GOP.
- La consola te muestra la **URL exacta** que tienes que abrir (también en
  `smb://<IP>/share/screenstream/url.txt`).

Es **solo imagen**: el audio sigue sonando en la consola. No hay mando a distancia ni
interacción con lo que ves en la TV.

---

## Requisitos

- Consola con **KNULLI** y SoC **Allwinner H700** (RG35XX H, RG35XX SP, RG35XX Plus, RG40XX H,
  RG40XX V). El script es genérico: solo necesita `ffmpeg` y `/dev/fb0`.
- La TV (o el PC) en la **misma red WiFi** que la consola.
- `ffmpeg` con libx264 (viene en KNULLI).

---

## Instalación

```bash
git clone https://github.com/vdirienzo/screenstream-knulli.git
cd screenstream-knulli
./install.sh
```

Por defecto conecta con `root@192.168.100.212`. Para otra consola:

```bash
SCREENSTREAM_HOST=192.168.1.50 SCREENSTREAM_PASS=linux ./install.sh
```

| Variable | Por defecto | Para qué |
|---|---|---|
| `SCREENSTREAM_HOST` | `192.168.100.212` | IP de la consola |
| `SCREENSTREAM_USER` | `root` | usuario SSH |
| `SCREENSTREAM_PASS` | (vacío) | contraseña; si no, se usa clave SSH |
| `SCREENSTREAM_MODE` | `udp` | `udp`, `http` o `tcp` |
| `SCREENSTREAM_PORT` | `8008` | puerto del stream |

Para desinstalar: `./uninstall.sh`.

---

## Uso

### 1. En la consola

**START → Ports → ScreenStream** abre el panel de control. Ahí:

- **A** enciende o apaga el stream.
- **B** vuelve a EmulationStation. **El stream sigue emitiendo** (el daemon vive aparte).
- El panel te dice el estado real, el bitrate, los fps y **la URL que hay que abrir en la TV**.

Los detalles de la interfaz están en [La interfaz](#la-interfaz).

### 2. En la TV o el PC

En un PC lo más rápido es `tools/watch.sh`, que abre el reproductor con sus flags de baja latencia
(el primero que encuentre: mpv, ffplay, VLC):

```bash
tools/watch.sh --mode udp --port 8008                      # mpv, ~0,35 s
tools/watch.sh --player ffplay --mode udp --port 8008      # ~0,39 s
tools/watch.sh --mode rtp --host 192.168.100.212           # RTP + SDP, ~0,31 s (lo más rápido)
tools/watch.sh --player vlc --mode http --print            # solo imprime el comando
```

A mano (latencias medidas con el banco, de la pantalla de la consola al frame en el PC):

| Reproductor | Comando | Latencia |
|---|---|---|
| **mpv** (RTP) | `mpv --profile=low-latency --untimed --demuxer-lavf-o-add=protocol_whitelist=[file,udp,rtp] stream.sdp` | **0,31 s** |
| **mpv** (UDP) | `mpv --profile=low-latency --untimed udp://@:8008` | 0,35 s |
| **ffplay** (UDP) | `ffplay -fflags nobuffer -flags low_delay -framedrop -sync ext udp://@:8008` | 0,39 s |
| **VLC** | `vlc --network-caching=100 udp://@:8008` (o `http://192.168.100.212:8008/stream.ts`) | no medida (ver abajo) |
| **Kodi** | Fuentes → Red → Añadir URL → `http://192.168.100.212:8008/stream.ts` | — |
| **Android TV / Fire TV** | VLC o MX Player → abrir la URL | — |

En RTP el reproductor necesita el `stream.sdp`: la consola lo deja en
`smb://<IP-consola>/share/screenstream/stream.sdp`, y `watch.sh` genera uno equivalente.

Los flags de VLC **importan**: sin ellos, el reproductor mete un segundo de búfer y parece lento.

```bash
--network-caching=100      # búfer de red (VLC por defecto: 1000 ms)
--clock-synchro=0          # la sincronización de reloj da tirones en streams en vivo
--avcodec-threads=1        # el frame threading retiene 2 x n_threads frames de retraso
--drop-late-frames --skip-frames
```

### 3. El modo UDP necesita una IP concreta

La consola solo puede enviar UDP **a una IP**: ffmpeg no puede hacer *broadcast* (no activa
`SO_BROADCAST`) y el *multicast* no suele pasar el IGMP snooping del router.

Por eso hay auto-descubrimiento: desde cualquier PC de la misma red, anúnciate y la consola te
manda el stream sola.

```bash
./tools/announce.sh                  # o:  echo x | nc -u -w1 192.168.100.212 8007
```

Averigua la IP de tu TV en el router y anúnciate desde un PC de la misma red.

**Alternativa**: usa el modo **HTTP** (`echo http > /userdata/screenstream/modo`), que funciona
desde cualquier IP sin discover, a cambio de ~0,5 s más de latencia.

---

## Rendimiento: qué se midió y qué se eligió

Todo lo de esta sección sale del banco de latencia (`tools/bench.py`, 2026-11-29, RG40XX-H con
KNULLI, Wi-Fi de 5 GHz, 3 rondas por variante): un marcador de color puro en el framebuffer y su
llegada al receptor, sin depender de los timestamps del contenedor.

### El hardware real

- **Allwinner H700 (familia H616): 4× Cortex-A53 a 1,512 GHz**, 973 MB de RAM, GPU Mali-G31,
  governor `schedutil`. *(No es un A55/G52: eso es otro SoC.)*
- **No hay encoder de vídeo por hardware usable**: ffmpeg 7.1.1 lista `h264_v4l2m2m`, pero no
  hay `/dev/video*` (solo `v4l-subdev*`); el motor Cedar (`/dev/cedar_dev`) requiere la libcedarc
  propietaria de Allwinner. Se codifica con **libx264 por software**: ~1,1-1,3 núcleos a 30 fps.
- **Wi-Fi RTL8821CS** (SDIO), 5 GHz, PHY 434 Mbit/s. TCP consola → PC: 10-16 Mbps con el ahorro de
  energía (lo que deja KNULLI), 27-28 Mbps sin él. El stream usa 2,5-3 Mbps.

### Arquitectura

ffmpeg hace todo el trabajo pesado (captura de `fbdev`, x264 `ultrafast` + `zerolatency`, sin
B-frames, GOP corto, y el transporte); Python solo lo vigila y habla con el panel. Un encoder en
Python puro no llega a 30 fps en un A53, y GStreamer no viene en KNULLI: ffmpeg es lo único
disponible que va en tiempo real. El daemon no está en el camino de los datos: ffmpeg escribe
directo al transporte (UDP, HTTP, TCP o RTP).

### Latencia por receptor y transporte

| Variante | Latencia (mediana, min-max) | CPU del encoder |
|---|---|---|
| **RTP + mpv** | **0,310 s** (0,301-0,316) | 100 % |
| UDP (MPEG-TS) + mpv | 0,347 s (0,320-0,355) | 106 % |
| RTP + ffplay | 0,355 s (0,333-0,357) | 133 % |
| UDP + ffplay | 0,385 s (0,369-0,388) | 132 % |
| UDP + ffmpeg sin flags (lo que medía el banco antiguo) | 1,06-1,10 s | — |

- **El receptor es la mayor parte de la latencia**: el mismo stream tarda 1,1 s con ffmpeg sin
  flags y 0,35 s con mpv. Los "0,85 s" que medía el banco antiguo eran sobre todo su receptor.
- **RTP ahorra ~35 ms** frente a MPEG-TS (no hay PCR ni búfer del demuxer).
- **VLC** no se pudo medir automáticamente: su filtro de capturas con salida de vídeo ficticia
  descarta frames por sí mismo. En una prueba local añade ~0,7 s sobre ffplay incluso con
  `--network-caching=100`. Para la menor latencia, mpv o ffplay.
- El objetivo de 80-120 ms no se alcanza con x264 por software a 640×480 en este SoC: la cadena
  completa (captura a 30 fps, codificación, red, decodificación) se queda en ~0,3 s.

### Perfiles (Configuración → Calidad)

| Perfil | fps / GOP | Latencia | CPU del encoder |
|---|---|---|---|
| **Fluida** (máxima fluidez) | 30 / 6 | 0,385 s | 132 % |
| **Equilibrada** | 24 / 6 | 0,400 s | 122 % |
| **Ligera** (Wi-Fi lento o juego exigente) | 20 / 10 | 0,458 s | 109 % |

### Ajustes del sistema

- **Ahorro de energía del Wi-Fi** (`wifi_powersave_off` en `config.json`, por defecto `false`).
  Quitarlo duplica el caudal TCP pero **no cambia la latencia** con este bitrate (0,374 s con y
  0,376 s sin). Si se activa, el daemon lo quita al emitir y lo restaura al parar.
- **Prioridad del encoder** (`encoder_nice`, por defecto `0`). Con 3 núcleos ocupados (como un
  emulador pesado) la latencia sube a 0,50 s; con `-10` baja a 0,46 s, pero el encoder le quita CPU
  al juego. Por defecto manda el juego.
- **Las marcas de tiempo salen del reloj de captura** (`-use_wallclock_as_timestamps`): antes cada
  frame se marcaba 1/fps después del anterior, y tras esperar al reproductor (HTTP/TCP) o tras un
  atasco del encoder la captura se ponía al día más rápido que el tiempo real. VLC heredaba esa
  espera como retraso (se llegó a ver más de 30 s). Al reiniciarse el encoder por un cambio de
  ajuste, `+initial_discontinuity` le dice al reproductor que resincronice.
- **Firewall del PC**: tiene que dejar entrar el puerto UDP del stream (en RTP también el
  siguiente, para RTCP). Por ejemplo `sudo ufw allow 8000:8010/udp`.

Para repetir la medición (para EmulationStation unos minutos y lo restaura al terminar):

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
  abrir el puerto: `sudo ufw allow 8008/udp`.
- En UDP, la IP de destino debe ser la del cliente: usa `./tools/announce.sh`.

**Va lento.**
- Comprueba los flags de VLC (sobre todo `--network-caching`).
- Si usas TCP, cambia a UDP: el búfer del socket es el problema.
- El throughput real del WiFi no es el límite: con el vídeo corriendo se miden **82 Mbit/s**
  entre consola y PC, y el stream usa 2-7 Mbit/s.

**La pantalla de la consola se queda en negro al mirarla desde la TV.**
- Es normal que el framebuffer se vea distinto; el emulador sigue en la consola.

**Solo se puede ver en un dispositivo a la vez.**
- Es el diseño: `-listen 1` acepta una sola conexión. Reinicia el stream para cambiarla.

**La consola se suspende y se corta el stream.**
- El launcher pone `batterysaver.extendedmode=none` mientras emite y lo restaura al parar.

**No aparece la entrada en el menú de Ports.**
- Reinicia EmulationStation (se relee el `gamelist.xml`).

---

## Cómo está hecho

```
```
console/screencastd.py       daemon: ffmpeg, socket de control, metricas, descubrimiento
console/ui.py                app pygame: lee el mando, habla con el socket, dibuja
console/layout.py            layout puro (estado -> operaciones de dibujo)
console/inputmap.py          mapa de entradas del mando (evento pygame -> accion)
console/ScreenStream.sh      launcher de ES: asegura el daemon y abre la UI
console/sscfg.py             config.json: carga, validacion, guardado atomico
console/ssmetrics.py         metricas del encoder (fichero -progress de ffmpeg)
console/ssclients.py         cliente conectado (parseo de /proc/net/tcp)
console/ssproto.py           protocolo JSON del socket de control
console/sswifi.py            ahorro de energia del Wi-Fi (iw)
console/menu.py              menus del panel (maquina de estados pura)
console/i18n.py              idiomas (gettext) y console/locale/*.po
install.sh / uninstall.sh    instalacion por SSH
tools/watch.sh               abre mpv / ffplay / VLC con baja latencia
tools/bench.py               banco de latencia v2 (mide el comando del daemon)
tools/announce.sh            el cliente se anuncia a la consola
tools/latency-bench.sh       banco de latencia antiguo (historico)
tools/red-detector.py        detector del frame rojo (video crudo)
tools/po2mo.py               compila las traducciones (sin GNU gettext)
tools/i18n-update.sh         regenera la plantilla de traducciones
tools/preview.py             dibuja las pantallas del panel en PNG
tests/                       tests (pytest, en un PC normal)
```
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
  escape y las comas de la expresión la parten en trozos. Por eso el detector lee video crudo.
- **El rojo del framebuffer no es `(255,0,0)`** sino `(253,0,0)`: la conversión entrega 253 y una
  comparación exacta nunca detectaría el marcador.
- **Los 5 s que se ven al abrir un stream con ffmpeg no son latencia**, son su sondeo
  (`analyzeduration`). Con `-analyzeduration 100000` el primer frame llega en 0,6 s.
- El ancho de un texto se mide con la fuente real (0,723 em por carácter): estimarlo a ojo
  sacaba el texto de la pantalla.
- El demuxer MPEG-TS de ffmpeg tiene `analyzeduration=5s` por defecto: al medir con ffmpeg como
  receptor aparecen 5 s falsos de latencia.
- El PCR del MPEG-TS son 33 bits: los timestamps epoch desbordan y dan measurements absurdos.
- **Con `setpts=N/fps` el reproductor heredaba las esperas**: en HTTP/TCP ffmpeg sondea el
  framebuffer al arrancar, espera al cliente y la captura se pone al día al doble de velocidad
  (medido: 15,9 s de vídeo en 9,5 s). Con las marcas del reloj de captura, tiempo real.
- **Un receptor ffmpeg que vuelca vídeo crudo no va al ritmo de las marcas de tiempo**: decodifica
  tan rápido como llega, así que no ve un retraso de timestamps. Para eso hace falta un reproductor
  que vaya a su ritmo (mpv sin `--untimed`, VLC).
- **En un SDP, `c=` es la dirección donde llega el medio** (el receptor). Con la IP de la consola,
  ffmpeg y mpv fallan con `bind failed: Cannot assign requested address`.
- **Con `-probesize 32` un receptor que entra con el stream en marcha no sabe el tamaño** (no ha
  visto un SPS): ffplay se las arregla, pero ffmpeg a vídeo crudo saca basura.
- **El VLC de flatpak tiene su propio `/tmp`**: lo que escribe ahí no aparece en el PC.
- La red de las consolas KNULLI puede ser **WPA2+WPA3**: si no conecta, baja a WPA1+WPA2 o activa
  el servicio experimental `WIRELESS_HYBRID_FIX` en *System Settings → Services*.

---

## Créditos

- **KNULLI** — [knulli.org](https://knulli.org) · [knulli-cfw/knulli-linux](https://github.com/knulli-cfw/knulli-linux)
- **Anbernic-H700-ScreenStream** de [DigiAlchemydsp](https://github.com/DigiAlchemydsp/Anbernic-H700-ScreenStream) (MIT) —
  inspiró el diseño original del pipeline `fb0 → H.264 → TCP`.
- **Batocera** — base de KNULLI.

Licencia MIT. Ver [LICENSE](LICENSE).
